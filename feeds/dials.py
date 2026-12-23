"""Build hourly dials from local snapshots only. All time boundaries are UTC."""
import argparse
from datetime import date, timedelta
from pathlib import Path
from statistics import mean, median

import snapshot as s

DAY = 86400000
PULSE = ("earthquakes", "firms", "nws", "gdacs", "eonet")
TENSION = ("violence", "share")
SOURCES = (*PULSE, "conflict")


def level(value):
    if value < 35:
        return 5, "Quiet"
    if value < 65:
        return 4, "Typical"
    if value < 80:
        return 3, "Elevated"
    if value <= 92:
        return 2, "High"
    return 1, "Very high"


def robust(value, baseline):
    center = median(baseline)
    mad = median(abs(x-center) for x in baseline)
    z = (value-center)/(1.4826*mad+1)
    return center, mad, z


def checked(path, key, now):
    data = s.read(path)
    digest = data.pop("sha256")
    version = {"earthquakes":2, "conflict":3, "history":2, "tension":2}.get(key,1)
    s.require(data["schema"] == f"arok.{key}.v{version}" and
              s.seal(data)["sha256"] == digest, "Invalid "+key)
    s.require(s.millis(data["generated_at"]) <= now, "Future "+key)
    return data


def observe(docs, now, *, daily=False):
    values, regions = {}, {}
    for key, doc in docs.items():
        end=s.millis(doc["generated_at"]) if daily else now
        if daily:
            if end>now or end//DAY!=now//DAY:
                continue
        elif doc.get("stale") or s.millis(doc["expires_at"]) <= now:
            continue
        if key == "conflict":
            values["violence"] = doc["violence_events"]
            if doc["total_events"]:
                values["share"] = 100*doc["conflict_events"]/doc["total_events"]
            values["conflict"] = doc["multi_source_events"]
            regions = doc["region_totals"]
        elif key == "firms":
            values[key] = doc["total_detections"]
        elif key in PULSE:
            field = {"nws":"effective", "gdacs":"start"}.get(key)
            times = (e["detail"][field] if field else e["occurred_at"] for e in doc["events"])
            values[key] = sum(end-DAY < s.millis(t) <= end for t in times)
    return values, regions


def envelope(key, now, **fields):
    version=2 if key in ("history","tension") else 1
    return s.seal(dict(schema=f"arok.{key}.v{version}", source="AROK", sequence=now,
                       generated_at=s.stamp(now), expires_at=s.stamp(now+7200000), **fields))


def update(old, now, values, regions, reset=False, complete=True):
    yesterday = date.fromisoformat(s.stamp(now)[:10])-timedelta(days=1)
    day = yesterday.isoformat()
    days = {} if reset else {k:dict(values=v["values"], regions=dict(v["regions"]))
                              for k,v in old.items() if 0 <= (yesterday-date.fromisoformat(k)).days < 35}
    # Each Pulse input freezes independently at its first fresh observation.
    row=days.setdefault(day,dict(values={},regions={}))
    sample=dict(row["values"])
    for key in PULSE:
        if key in values:
            sample.setdefault(key,values[key])
    # Keep all conflict fields and the regional snapshot from a single run.
    if complete and "violence" in values and "violence" not in sample:
        sample.update({k:values[k] for k in (*TENSION,"conflict") if k in values})
        counts=dict(regions)
        for previous in days.values():
            for k in previous["regions"]:
                counts.setdefault(k,[0,0])
        row["regions"]=counts
    row["values"]=sample
    s.require(reset or len(days)>=len(old),"History would shrink. Explicit reset required")
    recent=[v["regions"] for k,v in days.items() if (yesterday-date.fromisoformat(k)).days<30]
    keys={k for row in recent for k in row}
    ranked=sorted(keys,key=lambda k:(-sum(row.get(k,[0,0])[0] for row in recent),k))[:300]
    while True:
        top=set(ranked)
        for row in days.values():
            row["regions"]={k:v for k,v in row["regions"].items() if k in top}
        if len(s.encode(envelope("history",now,days=days)))+1<=400000:
            return days
        s.require(ranked,"History exceeds cap without regions")
        ranked=ranked[:-25]


def usual(history):
    result={"regions":{}}
    world=[row["values"]["conflict"] for row in history if "conflict" in row["values"]][-30:]
    if len(world)>=14:
        result["world"]=[median(world),len(world)]
    for region in {k for row in history for k in row["regions"]}:
        totals=[row["regions"][region][0] for row in history if region in row["regions"]][-30:]
        if len(totals)>=14:
            result["regions"][region]=[median(totals),len(totals)]
    return result


def score(key, days, now, values, current, conflict):
    keys = PULSE if key=="pulse" else TENSION
    history = [days[d] for d in sorted(days)]
    excluded = [k for k in keys if k not in values]
    inputs = {}
    scores = []
    progress = 30
    for k in keys:
        baseline = [day["values"][k] for day in history if k in day["values"]][-30:]
        progress = min(progress,len(baseline))
        entry = dict(current=values.get(k),days=len(baseline),s=None)
        if len(baseline)==30 and k in values:
            center,mad,z = robust(values[k],baseline)
            entry.update(median=center,mad=mad,s=max(-3,min(3,z)))
            scores.append(entry["s"])
        inputs[k] = entry
    result = dict(value=None,reason=None,level=None,band=None,days=progress,
                  inputs=inputs,excluded=excluded,movers=[])
    if progress<30:
        result["reason"]="Collecting a baseline"
    elif len(scores)*2<len(keys):
        result["reason"]="Fewer than half of inputs are fresh"
    else:
        value = 50+(50/3)*mean(scores)
        number,word = level(value)
        result.update(value=round(value,6),level=number,band=word)
        if key=="tension" and "violence" in values:
            names={event["id"]:event["name"] for event in conflict["events"]}
            for region,(_,count) in current.items():
                if count<20 or not names.get(region) or names[region]==region:
                    continue
                baseline=[d["regions"][region][1] for d in history if region in d["regions"]][-30:]
                if len(baseline)>=14:
                    center,_,z=robust(count,baseline)
                    if z <= 0:
                        continue
                    result["movers"].append(dict(id=region,name=names[region],count=count,
                                                 median=center,z=round(z,6)))
            result["movers"]=sorted(result["movers"],key=lambda m:(-m["z"],m["id"]))[:5]
    if key=="tension":
        result["usual"]=usual(history)
    return envelope(key,now,**result)


def run(folder, out, now, prior=None, reset=False):
    prior = prior if prior is not None else out/"history.json"
    try:
        old={} if reset else checked(prior,"history",now)["days"]
    except FileNotFoundError:
        s.require(not any((folder/(key+".json")).exists() for folder in (out,prior.parent)
                          for key in ("pulse","tension")),"Missing history beside existing dials")
        old={}
    s.require(isinstance(old,dict),"Invalid history days")
    if not reset and (out/"history.json").exists() and prior.resolve()!=(out/"history.json").resolve():
        saved=checked(out/"history.json","history",now)
        s.require(reset or len(old)>=len(saved["days"]),"Previous history shorter than destination")
    docs={k:checked(folder/(k+".json"),k,now) for k in SOURCES}
    values,regions=observe(docs,now)
    sample,counts=observe(docs,now,daily=True)
    days=update(old,now,sample,counts,reset,docs["conflict"]["slots_observed"]>=92)
    outputs={"history":envelope("history",now,days=days)}
    for key in ("pulse","tension"):
        outputs[key]=score(key,days,now,values,regions,docs["conflict"])
    # Validate all three before replacing any file.
    encoded={k:s.encode(doc)+b"\n" for k,doc in outputs.items()}
    s.require(not out.resolve().is_relative_to(s.SITE),"Refusing site output")
    s.require(len(encoded["history"])<=400000,"History exceeds 400 KB")
    for key,data in encoded.items():
        s.atomic(out/(key+".json"),data)
    return outputs


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--previous",type=Path)
    parser.add_argument("--generated",type=int,required=True)
    parser.add_argument("--reset",choices=["history.json"])
    args=parser.parse_args()
    run(args.folder,args.output,args.generated,args.previous,bool(args.reset))
