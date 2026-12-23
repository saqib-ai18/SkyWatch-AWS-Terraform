"""
SkyWatch poller — runs on an EventBridge schedule.

  1. Read query config from Secrets Manager (lat/lon/radius + source list).
  2. Fetch aircraft, trying each source in turn until one answers (failover).
  3. Archive the raw snapshot to S3.
  4. Put a small POINTER message on SQS (the claim-check pattern) — the
     snapshot itself can be megabytes, far past the 256 KB SQS limit, so
     the queue carries the S3 key rather than the payload.
  5. Emit CloudWatch metrics.

Why failover: OpenSky blocks AWS IP ranges outright, and adsb.lol began
timing out from Lambda too. A single hard-coded source makes the whole
pipeline hostage to one provider's firewall policy. Trying several in order
means one blocked source degrades throughput, not availability.
"""

import datetime
import json
import os
import urllib.error
import urllib.request

import boto3

SECRET_NAME = os.environ["SECRET_NAME"]
ARCHIVE_BUCKET = os.environ["ARCHIVE_BUCKET"]
QUEUE_URL = os.environ["QUEUE_URL"]
NAMESPACE = os.environ.get("METRIC_NAMESPACE", "SkyWatch")

# Each source is a URL template. All three return ADS-B Exchange-shaped JSON
# with an "ac" list, so the downstream detector needs no per-source branching.
DEFAULT_SOURCES = [
    "https://api.adsb.lol/v2/point/{lat}/{lon}/{radius}",
    "https://api.airplanes.live/v2/point/{lat}/{lon}/{radius}",
    "https://opendata.adsb.fi/api/v2/lat/{lat}/lon/{lon}/dist/{radius}",
]

# Short per-source timeout so all sources can be tried inside the Lambda's
# own timeout. A blocked source hangs on connect, so this bounds the damage.
PER_SOURCE_TIMEOUT = 8

_sm = boto3.client("secretsmanager")
_s3 = boto3.client("s3")
_sqs = boto3.client("sqs")
_cw = boto3.client("cloudwatch")


def _metric(name, value, unit="Count", **dims):
    try:
        _cw.put_metric_data(
            Namespace=NAMESPACE,
            MetricData=[{
                "MetricName": name,
                "Value": value,
                "Unit": unit,
                "Dimensions": [{"Name": k, "Value": str(v)} for k, v in dims.items()],
            }],
        )
    except Exception as e:  # metrics must never break the pipeline
        print(f"metric {name} failed: {e}")


def _get_config():
    raw = _sm.get_secret_value(SecretId=SECRET_NAME)["SecretString"]
    cfg = json.loads(raw)
    if cfg.get("lat") is None or cfg.get("lon") is None:
        raise ValueError("Secret must contain numeric 'lat' and 'lon'")
    sources = cfg.get("sources") or DEFAULT_SOURCES
    return {
        "lat": cfg["lat"],
        "lon": cfg["lon"],
        "radius_nm": int(cfg.get("radius_nm", 250)),
        "sources": sources,
        "api_key": (cfg.get("api_key") or "").strip(),
    }


def _fetch(cfg):
    """Try each source in order. Returns (data, source_url) or raises."""
    errors = []
    headers = {"Accept": "application/json", "User-Agent": "SkyWatch/1.0"}
    if cfg["api_key"]:
        headers["api-auth"] = cfg["api_key"]

    for template in cfg["sources"]:
        url = template.format(
            lat=cfg["lat"], lon=cfg["lon"], radius=cfg["radius_nm"]
        )
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=PER_SOURCE_TIMEOUT) as r:
                data = json.loads(r.read())
            if not isinstance(data.get("ac"), list):
                raise ValueError("response has no 'ac' list")
            print(f"source OK: {url} ({len(data['ac'])} aircraft)")
            return data, url
        except Exception as e:
            print(f"source FAILED: {url} -> {type(e).__name__}: {e}")
            errors.append(f"{url}: {type(e).__name__}")
            _metric("SourceFailure", 1, source=template.split("/")[2])

    raise RuntimeError("all sources failed: " + "; ".join(errors))


def lambda_handler(event, context):
    started = datetime.datetime.now(datetime.timezone.utc)

    try:
        cfg = _get_config()
        data, source = _fetch(cfg)
    except Exception as e:
        _metric("PollFailure", 1)
        print(f"poll failed: {e}")
        raise  # let Lambda mark the invocation failed so the alarm fires

    aircraft = data.get("ac") or []

    # Archive the raw snapshot. Keyed by time so it partitions naturally.
    key = "snapshots/{}/{}.json".format(
        started.strftime("%Y/%m/%d"), started.strftime("%H%M%S")
    )
    _s3.put_object(
        Bucket=ARCHIVE_BUCKET,
        Key=key,
        Body=json.dumps(data).encode(),
        ContentType="application/json",
    )

    # Claim check: the queue carries a pointer, not the payload.
    _sqs.send_message(
        QueueUrl=QUEUE_URL,
        MessageBody=json.dumps({
            "bucket": ARCHIVE_BUCKET,
            "key": key,
            "aircraft_count": len(aircraft),
            "source": source,
            "fetched_at": started.isoformat(),
            "query": {
                "lat": cfg["lat"], "lon": cfg["lon"], "radius_nm": cfg["radius_nm"],
            },
        }),
    )

    _metric("AircraftFetched", len(aircraft))
    _metric("PollSuccess", 1)

    result = {
        "ok": True,
        "aircraft_fetched": len(aircraft),
        "source": source,
        "s3_key": key,
    }
    print(json.dumps(result))
    return result
