"""
SkyWatch detector — driven by SQS.

For each pointer message: read the raw snapshot from S3, enrich every
aircraft (flight phase, unit conversion), classify notable events
(emergency squawks, rapid descent), write a time-series row per aircraft to
DynamoDB, and publish any emergencies to SNS.

Failures here are deliberately NOT swallowed: an exception returns the
message to the queue, and after maxReceiveCount it lands in the DLQ where
it can be inspected. That is the reliability property the DLQ exists for.
"""

import datetime
import json
import os
from decimal import Decimal

import boto3

TABLE_NAME = os.environ["TABLE_NAME"]
TOPIC_ARN = os.environ["TOPIC_ARN"]
NAMESPACE = os.environ.get("METRIC_NAMESPACE", "SkyWatch")
TTL_DAYS = int(os.environ.get("TTL_DAYS", "7"))

_s3 = boto3.client("s3")
_sns = boto3.client("sns")
_cw = boto3.client("cloudwatch")
_table = boto3.resource("dynamodb").Table(TABLE_NAME)

EMERGENCY_SQUAWKS = {
    "7500": "hijack",
    "7600": "radio failure",
    "7700": "general emergency",
}


def _metric(name, value, unit="Count"):
    try:
        _cw.put_metric_data(
            Namespace=NAMESPACE,
            MetricData=[{"MetricName": name, "Value": value, "Unit": unit}],
        )
    except Exception as e:
        print(f"metric {name} failed: {e}")


def _num(x):
    """alt_baro can be the string 'ground'; keep only real numbers."""
    return x if isinstance(x, (int, float)) else None


def _dec(x):
    return Decimal(str(x)) if isinstance(x, (int, float)) else None


def _phase(alt_ft, vrate_fpm):
    if alt_ft is None:
        return "unknown"
    if vrate_fpm is None:
        return "cruise"
    if vrate_fpm > 300:
        return "climb"
    if vrate_fpm < -300:
        return "descent"
    return "cruise"


def _classify(a, alt_ft, vrate):
    """Return a list of event dicts for one aircraft."""
    events = []
    squawk = a.get("squawk")
    if squawk in EMERGENCY_SQUAWKS:
        events.append({
            "type": "emergency_squawk",
            "detail": EMERGENCY_SQUAWKS[squawk],
            "squawk": squawk,
            "severity": "high",
        })
    emer = a.get("emergency")
    if emer and emer != "none":
        events.append({
            "type": "emergency_flag", "detail": emer, "severity": "high",
        })
    # Rapid descent: steep sink rate while still well above the ground.
    if vrate is not None and alt_ft is not None and vrate < -3000 and alt_ft > 5000:
        events.append({
            "type": "rapid_descent",
            "detail": f"{int(vrate)} ft/min at {int(alt_ft)} ft",
            "severity": "medium",
        })
    return events


def _process_snapshot(bucket, key, source):
    body = _s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    data = json.loads(body)
    aircraft = data.get("ac") or []

    now = datetime.datetime.now(datetime.timezone.utc)
    snapshot_time = int(now.timestamp())
    snapshot_day = now.strftime("%Y-%m-%d")
    expires_at = snapshot_time + TTL_DAYS * 86400

    airborne = on_ground = 0
    alts = []
    all_events = []
    written = 0

    with _table.batch_writer() as bw:
        for a in aircraft:
            hex_id = a.get("hex")
            if not hex_id:
                continue

            alt_ft = _num(a.get("alt_baro"))
            ground = a.get("alt_baro") == "ground"
            vrate = a.get("baro_rate")
            callsign = (a.get("flight") or "").strip()

            if ground:
                on_ground += 1
            else:
                airborne += 1
            if alt_ft is not None:
                alts.append(alt_ft)

            events = _classify(a, alt_ft, vrate)
            for ev in events:
                ev["icao24"] = hex_id
                ev["callsign"] = callsign or None
                all_events.append(ev)

            item = {
                # PK/SK give a real time series: one row per aircraft per poll.
                "icao24": hex_id,
                "snapshot_time": snapshot_time,
                # GSI lets the API query "everything recent" across aircraft.
                "snapshot_day": snapshot_day,
                "callsign": callsign or "n/a",
                "registration": a.get("r") or "n/a",
                "aircraft_type": a.get("t") or "n/a",
                "altitude_ft": _dec(alt_ft),
                "on_ground": ground,
                "ground_speed_kt": _dec(a.get("gs")),
                "heading_deg": _dec(a.get("track")),
                "vertical_rate_fpm": _dec(vrate),
                "latitude": _dec(a.get("lat")),
                "longitude": _dec(a.get("lon")),
                "squawk": a.get("squawk") or "n/a",
                "phase": _phase(alt_ft, vrate),
                "event_count": len(events),
                "source": source,
                "expires_at": expires_at,  # DynamoDB TTL: rows self-delete
            }
            bw.put_item(Item={k: v for k, v in item.items() if v is not None})
            written += 1

    summary = {
        "snapshot_time": snapshot_time,
        "aircraft_total": len(aircraft),
        "items_written": written,
        "airborne": airborne,
        "on_ground": on_ground,
        "max_altitude_ft": max(alts) if alts else None,
        "avg_altitude_ft": round(sum(alts) / len(alts)) if alts else None,
        "events": all_events,
    }

    if all_events:
        high = [e for e in all_events if e["severity"] == "high"]
        _sns.publish(
            TopicArn=TOPIC_ARN,
            Subject=f"SkyWatch: {len(all_events)} event(s) detected",
            Message=json.dumps({
                "detected_at": now.isoformat(),
                "high_severity": len(high),
                "events": all_events[:25],
            }, indent=2),
        )
        _metric("EventsDetected", len(all_events))
        _metric("HighSeverityEvents", len(high))
    else:
        _metric("EventsDetected", 0)

    _metric("AircraftStored", written)
    return summary


def lambda_handler(event, context):
    results = []
    for record in event.get("Records", []):
        msg = json.loads(record["body"])
        summary = _process_snapshot(
            msg["bucket"], msg["key"], msg.get("source", "unknown")
        )
        print(json.dumps({
            "s3_key": msg["key"],
            "aircraft_total": summary["aircraft_total"],
            "items_written": summary["items_written"],
            "events": len(summary["events"]),
        }))
        results.append(summary)
    return {"processed": len(results)}
