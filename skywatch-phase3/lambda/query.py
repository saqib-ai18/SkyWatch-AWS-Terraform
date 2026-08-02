"""
SkyWatch query API — the read path, behind API Gateway.

Routes:
  GET /aircraft              latest snapshot summary across the region
  GET /aircraft/{icao24}     time-series track for one aircraft
  GET /stats                 aggregates over a window (default 1 hour)
  GET /emergencies           aircraft that carried events recently
  GET /health                liveness

This is where the time-series storage pays off: /aircraft/{icao24} is a
DynamoDB Query on the partition key with a sort-key range, which is exactly
what the icao24 + snapshot_time schema was designed for.
"""

import datetime
import json
import os
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

TABLE_NAME = os.environ["TABLE_NAME"]
TIME_INDEX = os.environ.get("TIME_INDEX", "TimeIndex")

_table = boto3.resource("dynamodb").Table(TABLE_NAME)


class DecimalEncoder(json.JSONEncoder):
    """DynamoDB returns Decimals; JSON needs plain numbers."""

    def default(self, o):
        if isinstance(o, Decimal):
            return int(o) if o % 1 == 0 else float(o)
        return super().default(o)


def _resp(code, body):
    return {
        "statusCode": code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, cls=DecimalEncoder),
    }


def _recent_items(minutes=60, limit=1000):
    """Query the GSI for everything in the last N minutes."""
    now = datetime.datetime.now(datetime.timezone.utc)
    since = int((now - datetime.timedelta(minutes=minutes)).timestamp())
    items = []
    # A window can straddle midnight, so query today and yesterday.
    for day_offset in (0, 1):
        day = (now - datetime.timedelta(days=day_offset)).strftime("%Y-%m-%d")
        resp = _table.query(
            IndexName=TIME_INDEX,
            KeyConditionExpression=Key("snapshot_day").eq(day)
            & Key("snapshot_time").gte(since),
            Limit=limit,
            ScanIndexForward=False,
        )
        items.extend(resp.get("Items", []))
        if len(items) >= limit:
            break
    return items[:limit]


def _latest(items):
    """Keep only the newest row per aircraft."""
    newest = {}
    for it in items:
        k = it["icao24"]
        if k not in newest or it["snapshot_time"] > newest[k]["snapshot_time"]:
            newest[k] = it
    return list(newest.values())


def route_aircraft(limit=100, minutes=15):
    # Fetch well more raw rows than the requested aircraft count: the table
    # holds one row per aircraft PER POLL, so a 60-minute window can contain
    # a dozen rows for the same aircraft. Under-fetching here was why the
    # board appeared capped.
    raw = _recent_items(minutes=minutes, limit=max(limit * 8, 1000))
    items = _latest(raw)
    airborne = [i for i in items if not i.get("on_ground")]
    alts = [float(i["altitude_ft"]) for i in items if i.get("altitude_ft") is not None]
    return _resp(200, {
        "service": "SkyWatch",
        "endpoint": "/aircraft",
        "window_minutes": minutes,
        "observations": len(raw),
        "aircraft_total": len(items),
        "airborne": len(airborne),
        "on_ground": len(items) - len(airborne),
        "max_altitude_ft": max(alts) if alts else None,
        "avg_altitude_ft": round(sum(alts) / len(alts)) if alts else None,
        "returned": min(limit, len(items)),
        "sample": sorted(items, key=lambda i: i["snapshot_time"], reverse=True)[:limit],
    })


def route_track(icao24):
    resp = _table.query(
        KeyConditionExpression=Key("icao24").eq(icao24.lower()),
        ScanIndexForward=True,
        Limit=500,
    )
    points = resp.get("Items", [])
    if not points:
        return _resp(404, {"error": "no track found", "icao24": icao24})
    return _resp(200, {
        "service": "SkyWatch",
        "endpoint": "/aircraft/{icao24}",
        "icao24": icao24,
        "callsign": points[-1].get("callsign"),
        "aircraft_type": points[-1].get("aircraft_type"),
        "point_count": len(points),
        "first_seen": points[0]["snapshot_time"],
        "last_seen": points[-1]["snapshot_time"],
        "track": [{
            "t": p["snapshot_time"],
            "lat": p.get("latitude"),
            "lon": p.get("longitude"),
            "alt_ft": p.get("altitude_ft"),
            "phase": p.get("phase"),
        } for p in points],
    })


def route_stats(minutes):
    items = _recent_items(minutes=minutes)
    uniq = _latest(items)
    phases = {}
    types = {}
    for i in uniq:
        phases[i.get("phase", "unknown")] = phases.get(i.get("phase", "unknown"), 0) + 1
        t = i.get("aircraft_type", "n/a")
        types[t] = types.get(t, 0) + 1
    top = sorted(types.items(), key=lambda kv: kv[1], reverse=True)[:10]
    return _resp(200, {
        "service": "SkyWatch",
        "endpoint": "/stats",
        "window_minutes": minutes,
        "observations": len(items),
        "unique_aircraft": len(uniq),
        "by_phase": phases,
        "top_aircraft_types": [{"type": t, "count": c} for t, c in top],
    })


def route_emergencies(minutes):
    items = [i for i in _recent_items(minutes=minutes) if int(i.get("event_count", 0)) > 0]
    return _resp(200, {
        "service": "SkyWatch",
        "endpoint": "/emergencies",
        "window_minutes": minutes,
        "count": len(items),
        "aircraft": [{
            "icao24": i["icao24"],
            "callsign": i.get("callsign"),
            "squawk": i.get("squawk"),
            "altitude_ft": i.get("altitude_ft"),
            "seen_at": i["snapshot_time"],
        } for i in sorted(items, key=lambda i: i["snapshot_time"], reverse=True)[:50]],
    })


def lambda_handler(event, context):
    path = event.get("rawPath") or event.get("path") or "/"
    params = event.get("queryStringParameters") or {}
    try:
        minutes = max(1, min(int(params.get("minutes", 60)), 1440))
    except (TypeError, ValueError):
        minutes = 60

    try:
        limit = max(1, min(int(params.get("limit", 100)), 500))
    except (TypeError, ValueError):
        limit = 100

    try:
        if path.startswith("/aircraft/"):
            return route_track(path.split("/aircraft/", 1)[1].strip("/"))
        if path.rstrip("/") == "/aircraft":
            return route_aircraft(limit, minutes)
        if path.rstrip("/") == "/stats":
            return route_stats(minutes)
        if path.rstrip("/") == "/emergencies":
            return route_emergencies(minutes)
        if path.rstrip("/") == "/health":
            return _resp(200, {"service": "SkyWatch", "status": "ok"})
        return _resp(404, {
            "error": "unknown route",
            "path": path,
            "routes": ["/aircraft", "/aircraft/{icao24}", "/stats",
                       "/emergencies", "/health"],
        })
    except Exception as e:
        return _resp(500, {"error": type(e).__name__, "message": str(e)})
