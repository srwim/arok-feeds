import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time

SITE = (Path(__file__).resolve().parents[1] / "site").resolve()
def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      allow_nan=False, separators=(",", ":")).encode("utf-8")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def stamp(ms):
    require(type(ms) is int and 0 <= ms < 253402300799000, "Invalid timestamp")
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(
        timespec="milliseconds").replace("+00:00", "Z")


def number(value, low, high):
    require(type(value) in (int, float) and low <= value <= high and math.isfinite(value),
            "Invalid number")
    return float(value)


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def publish(source, output, loader, *, now_ms=None, require_fresh=False, cap=300000):
    source = Path(source).resolve()
    output = Path(output).resolve()
    status = output.with_name(output.name + ".status.json")
    require(not output.is_relative_to(SITE) and not status.resolve().is_relative_to(SITE),
            "Output must be outside site/")
    require(output != source and status.resolve() != source, "Output collides with input")
    require(not status.is_symlink(), "Refusing linked status file")
    if now_ms is None:
        now_ms = time.time_ns() // 1_000_000
    try:
        snapshot = loader(source)
        require(len(encode(snapshot))+1 <= cap, "Snapshot exceeds byte limit")
        sequence = snapshot["sequence"]
        require(sequence <= now_ms + 60000, "Future feed timestamp")
        stale = now_ms >= int(datetime.fromisoformat(snapshot["expires_at"]).timestamp()*1000)
        require(not require_fresh or not stale, "Expired snapshot")
        if output.exists():
            previous = json.loads(output.read_bytes())
            require(isinstance(previous,dict) and previous.get("schema") == snapshot["schema"], "Unknown destination")
            digest = previous.pop("sha256")
            require(digest == sha256(encode(previous)).hexdigest(), "Invalid existing digest")
            require(sequence >= previous["sequence"], "Out-of-order snapshot")
            if sequence == previous["sequence"] and snapshot.get("minimum_magnitude") == previous.get("minimum_magnitude"):
                require(digest == snapshot["sha256"], "Changed snapshot at identical sequence")
        atomic(output, encode(snapshot) + b"\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        atomic(status, encode(dict(stale=True, reason=type(exc).__name__, checked_at=stamp(now_ms))) + b"\n")
        raise ValueError(f"Snapshot rejected: {exc}") from exc
    atomic(status, encode(dict(stale=stale, sequence=sequence, checked_at=stamp(now_ms))) + b"\n")
    return snapshot



def seal(payload):
    payload["sha256"] = sha256(encode(payload)).hexdigest()
    return payload


def millis(value):
    if type(value) is int:
        stamp(value)
        return value
    require(isinstance(value, str) and value.strip(), "Missing time")
    try:
        d = datetime.fromisoformat(value)
    except ValueError:
        from email.utils import parsedate_to_datetime
        d = parsedate_to_datetime(value)
    require(d.tzinfo is not None, "Missing time zone")
    return int(d.timestamp()*1000)


def point(x,y):
    return dict(longitude=number(x,-180,180),latitude=number(y,-90,90))


def event(identity,title,category,when,updated,url,source,detail,**geometry):
    require(all(isinstance(s,str) and s.strip() for s in (identity,title,category,url)), "Missing event field")
    require(url.startswith(("https://","http://")), "Bad link")
    return dict(id=identity,title=title,category=category,occurred_at=stamp(millis(when)),
                updated_at=stamp(millis(updated)),url=url,source_name=source,detail=detail,**geometry)


def latest(items):
    by_id = {}
    for item in items:
        old = by_id.get(item["id"])
        if old is None or (item["updated_at"],encode(item)) > (old["updated_at"],encode(old)):
            by_id[item["id"]] = item
    return sorted(by_id.values(),key=lambda e:(e["occurred_at"],e["id"]),reverse=True)


def envelope(layer,source,generated,minutes,events):
    return seal(dict(schema="arok."+layer+".v1",source=source,sequence=generated,
                     generated_at=stamp(generated),expires_at=stamp(generated+minutes*60000),events=events))


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def cli(normalize,cap=300000):
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--generated",type=int,required=True,help="UTC collection time in milliseconds")
    parser.add_argument("--require-fresh",action="store_true")
    args=parser.parse_args()
    snap=publish(args.source,args.output,lambda p:normalize(p,args.generated),
                 cap=cap,require_fresh=args.require_fresh)
    print(snap["schema"],len(snap["events"]),snap["sha256"])


def fit(pack,count,cap):
    lo,hi=0,count
    while lo<hi:
        mid=(lo+hi+1)//2
        if len(encode(pack(mid)))+1<=cap:
            lo=mid
        else:
            hi=mid-1
    return pack(lo)


def simplify(points,tolerance=.01):
    # Iterative Douglas-Peucker using distance to the finite segment.
    require(len(points)>=4 and points[0]==points[-1],"Invalid ring")
    for p in points:
        point(*p)
    keep={0,len(points)-1}
    stack=[(0,len(points)-1)]
    while stack:
        a,b=stack.pop()
        x,y=points[a]
        dx,dy=points[b][0]-x,points[b][1]-y
        best=tolerance
        index=None
        for i in range(a+1,b):
            u,v=points[i][0]-x,points[i][1]-y
            t=max(0,min(1,(dx*u+dy*v)/(dx*dx+dy*dy or 1)))
            dist=math.hypot(u-t*dx,v-t*dy)
            if dist>best:
                best,index=dist,i
        if index is not None:
            keep.add(index)
            stack.extend([(a,index),(index,b)])
    return [points[i] for i in sorted(keep)] if len(keep)>=4 else points


def shape(g):
    if g is None:
        return {}
    require(isinstance(g,dict),"Invalid geometry")
    coords=g["coordinates"]
    if g["type"]=="Point":
        return point(*coords)
    require(g["type"] in ("Polygon","MultiPolygon") and coords,"Unsupported geometry")
    polygons=[coords] if g["type"]=="Polygon" else coords
    return dict(geometry=dict(type="MultiPolygon",coordinates=[
        [simplify(r) for r in polygon] for polygon in polygons]))
