"""Publish a complete local USGS GeoJSON snapshot. No HTTP client."""
import argparse
from pathlib import Path
import sys
import snapshot
from snapshot import SITE, encode, require, number, stamp

SCHEMA = "arok.earthquakes.v2"
MINIMUM = 4.5
TTL_MS = 30 * 60 * 1000


def normalize(doc, minimum=MINIMUM):
    minimum = number(minimum, 0, 15)
    require(isinstance(doc, dict) and doc.get("type") == "FeatureCollection", "Expected GeoJSON")
    meta, features = doc["metadata"], doc["features"]
    require(isinstance(meta, dict) and meta.get("status", 200) == 200, "Bad feed status")
    require(isinstance(features, list) and type(meta["count"]) is int
            and meta["count"] == len(features), "Incomplete collection")
    generated = meta["generated"]
    generated_at = stamp(generated)
    latest = {}
    for f in features:
        require(isinstance(f, dict) and f.get("type") == "Feature", "Bad feature")
        identity, p = f["id"], f["properties"]
        require(isinstance(identity, str) and identity.strip() and isinstance(p, dict), "Bad identity")
        updated = p["updated"]
        stamp(updated)
        require(updated <= generated, "Revision newer than collection")
        status = p.get("status")
        require(isinstance(status, str) and status.strip(), "Missing status")
        removed = status.lower() in {"deleted", "retracted", "withdrawn"}
        event = None
        if not removed:
            require(isinstance(p.get("type"), str), "Missing event type")
        if not removed and p["type"] == "earthquake" and p["mag"] is not None:
            mag = number(p["mag"], -10, 15)
            when = stamp(p["time"])
            require(p["time"] <= updated, "Revision predates earthquake")
            g = f["geometry"]
            require(isinstance(g, dict) and g.get("type") == "Point", "Expected Point")
            coords = g["coordinates"]
            require(isinstance(coords, list) and len(coords) == 3, "Expected longitude, latitude, depth")
            lon, lat, depth = coords
            require(p.get("place") is None or isinstance(p["place"],str), "Invalid place")
            event = dict(id=identity, magnitude=mag, place=p.get("place"), occurred_at=when,
                         updated_at=stamp(updated), longitude=number(lon,-180,180),
                         latitude=number(lat,-90,90), depth_km=number(depth,-100,1000))
            url = p.get("url")
            if url:
                require(isinstance(url, str) and url.startswith("https://earthquake.usgs.gov/"),
                        "Invalid USGS link")
                event["url"] = url
        # Resolve all revisions before magnitude filtering, including downgrades.
        old = latest.get(identity)
        if old is None or updated > old[0] or (updated == old[0] and removed):
            latest[identity] = (updated, removed, event)
        elif updated == old[0] and not old[1]:
            require(old[2] == event, "Conflicting revisions with identical time")
    events = [event for _,_,event in latest.values() if event and event["magnitude"] >= minimum]
    events.sort(key=lambda e: e["id"])
    events.sort(key=lambda e: e["occurred_at"], reverse=True)
    result = dict(schema=SCHEMA, source="USGS", sequence=generated, generated_at=generated_at,
                  expires_at=stamp(generated + TTL_MS), minimum_magnitude=minimum, events=events)
    return snapshot.seal(result)


def publish(source, output, minimum=MINIMUM, *, now_ms=None, require_fresh=False):
    return snapshot.publish(source,output,lambda p:normalize(snapshot.read(p),minimum),
                            now_ms=now_ms,require_fresh=require_fresh)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--minimum", type=float, default=MINIMUM)
    parser.add_argument("--require-fresh", action="store_true")
    args = parser.parse_args()
    try:
        snapshot = publish(args.source, args.output, args.minimum, require_fresh=args.require_fresh)
    except (ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(len(snapshot["events"]), "events, sequence", snapshot["sequence"], "sha256", snapshot["sha256"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
