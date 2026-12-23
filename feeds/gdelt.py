"""Offline GDELT file reader. The disabled workflow handles transport."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import html
import hashlib
from pathlib import Path
import re
from urllib.parse import urlsplit, parse_qsl
import zipfile
import zlib
import snapshot as s

DAY = 86400000
SOURCE = "The GDELT Project"
GROUPS = {"14":"unrest", "15":"force posture", "17":"coercion",
          "18":"violence", "19":"violence", "20":"violence"}
# Checked against live GKG files on 2026-12-23. Names with no matches are harmless.
TOPICS = {
    "conflict": {"ARMEDCONFLICT","MILITARY","WAR","WB_2432_CONFLICT_AND_VIOLENCE"},
    "terrorism": {"TERROR","TERRORISM","TAX_TERROR_GROUP"},
    "unrest": {"PROTEST","RIOT","GENERAL_STRIKE"},
    "cyber": {"CYBER_ATTACK","CYBER_SECURITY","CYBERCRIME"},
    "disaster": {"NATURAL_DISASTER","ENV_FLOOD","ENV_EARTHQUAKE","ENV_WILDFIRE"}
}


def utc(value):
    d=datetime.strptime(value,"%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    return int(d.timestamp()*1000)


def domain(url):
    try:
        u=urlsplit(url)
        if u.scheme=="https" and u.hostname and u.username is None and u.password is None and "\\" not in url and not re.search(r"\s",url):
            return u.hostname.removeprefix("www.")
    except ValueError:
        pass
    return ""


def files(index, verify=True, optional=False):
    result={}
    for line in index.read_text("utf-8-sig").splitlines():
        if not line.strip():
            continue
        length,checksum,url=line.split()
        name=Path(urlsplit(url).path).name
        for kind in ("export","gkg"):
            if re.fullmatch(r"\d{14}\."+kind+r"\.CSV(?:\.zip)?",name,re.I):
                path=index.parent/name
                try:
                    if verify and path.exists():
                        s.require(path.stat().st_size==int(length),"Incomplete GDELT download")
                        with path.open("rb") as stream:
                            digest=hashlib.md5(usedforsecurity=False)
                            for block in iter(lambda:stream.read(1048576),b""):
                                digest.update(block)
                        s.require(digest.hexdigest()==checksum.lower(),"GDELT MD5 mismatch")
                except (OSError,ValueError):
                    if optional and kind=="gkg":
                        continue
                    raise
                result[kind]=path
    if optional and "export" in result:
        if "gkg" in result and result["gkg"].name[:14]!=result["export"].name[:14]:
            del result["gkg"]
        return result
    s.require(set(result)=={"export","gkg"},"Missing GDELT input")
    s.require(len({p.name[:14] for p in result.values()})==1,"Mismatched newest slots")
    return result


SLOT=15*60*1000


def slot_name(t):
    return datetime.fromtimestamp(t/1000,timezone.utc).strftime("%Y%m%d%H%M%S")


def plan(index,prior):
    latest=utc(files(index,False,optional=True)["export"].name[:14])
    last=(prior or {}).get("last_slot")
    # The first run fetches a full day.
    cursor=utc(last) if last else latest-96*SLOT
    s.require(cursor<=latest and cursor%SLOT==latest%SLOT==0,"Invalid slot order")
    first=max(cursor+SLOT,latest-95*SLOT)
    pending=list(range(first,latest+1,SLOT))
    gaps={utc(t) for t in (prior or {}).get("gap_slots",[]) if utc(t)>latest-DAY}
    # Retry earlier export 404s when advancing, until they age out.
    if pending:
        pending=sorted(set(pending)|gaps)
    return latest,pending,gaps


def editions(latest,pending):
    return [t for t in reversed(pending) if t>latest-8*SLOT]


def validate_export(path,slot):
    count=skipped=0
    for f in rows(path,61):
        count+=1
        if utc(f[59])!=slot:
            skipped+=1
            continue
        int(f[0])
        if f[28] in GROUPS:
            kind=int(f[51] or 0)
            if kind in POINT_RANK and f[56] and f[57]:
                s.point(float(f[57]),float(f[56]))
            if domain(f[60]):
                int(f[33])
    s.require(count>0,"Empty export")
    if skipped*2>count:
        print("Rows skipped for slot mismatch:",skipped)
        raise ValueError("Majority of rows outside export slot")
    return skipped


def inputs(index,prior):
    newest=files(index,optional=True)
    latest,pending,gaps=plan(index,prior)
    pairs=[]
    skipped=0
    for t in pending:
        slot=slot_name(t)
        pair={k:p.with_name(slot+p.name[14:]) for k,p in newest.items()}
        if (index.parent/(slot+".404")).exists():
            gaps.add(t)
            continue
        s.require(pair["export"].is_file(),"Missing export without 404 marker")
        try:
            skipped+=validate_export(pair["export"],t)
        except (ValueError,OSError,OverflowError,zipfile.BadZipFile,RuntimeError,EOFError,zlib.error) as exc:
            print("Export gap",slot,type(exc).__name__)
            gaps.add(t)
            continue
        gaps.discard(t)
        if t<=latest-8*SLOT or not pair.get("gkg") or not pair["gkg"].is_file():
            pair.pop("gkg",None)
        pairs.append(pair)
    if skipped:
        print("Rows skipped for slot mismatch:",skipped)
    return pairs,dict(last_slot=slot_name(latest),gap_slots=[slot_name(t) for t in sorted(gaps)],
                      missing_slots=len(gaps))


def rows(path,count):
    if isinstance(path,list):
        for part in path:
            yield from rows(part,count)
        return
    if path.suffix==".zip":
        with zipfile.ZipFile(path) as z:
            info,=z.infolist()
            s.require(info.file_size<256000000,"Oversized archive")
            data=z.read(info)
    else:
        data=path.read_bytes()
    for line in data.decode("utf-8-sig").splitlines():
        if not line.strip():
            continue
        fields=line.split("\t")
        s.require(len(fields)==count,"Invalid GDELT row width")
        yield fields


POINT_RANK={None:0,1:1,3:2,4:2,2:3,5:3}
STATE_CAP=3000000
DISPLAY_CAP=300000
CATEGORIES=tuple(dict.fromkeys(GROUPS.values()))


def envelope(schema, now, **fields):
    return s.seal(dict(schema="arok."+schema, source=SOURCE, sequence=now,
                       generated_at=s.stamp(now), expires_at=s.stamp(now+1800000), **fields))


def export_rows(paths):
    for path in paths if isinstance(paths,list) else [paths]:
        expected=path.name[:14] if path.name[:14].isdigit() else None
        for row in rows(path,61):
            if expected is None or row[59]==expected:
                yield row


def advance(export, now, old, coverage, pool, table=None):
    table=directory(OUTLETS) if table is None else table
    # Slots, not individual records, are the unit of replay and expiry.
    latest=utc(coverage["last_slot"])
    floor=latest-DAY
    gaps={utc(v) for v in coverage["gap_slots"]}
    old=old or {}
    prior=[utc(v) for v in old.get("slots",[])]
    start=utc(old["last_slot"])+SLOT if old else floor+SLOT
    recovered={utc(v) for v in old.get("gap_slots",[]) if floor<utc(v)<=latest}-gaps
    times=sorted(recovered | {t for t in prior if floor<t<=latest} |
                 (set(range(max(start,floor+SLOT),latest+1,SLOT))-gaps))
    index={t:i for i,t in enumerate(times)}
    totals={t:[t,0,0,0,0,0] for t in times}
    for row in old.get("totals",[]):
        if row[0] in index:
            totals[row[0]]=row[:]
    buckets={(index[prior[i]],region):counts for i,region,*counts in old.get("rows",[])
             if prior[i] in index}
    regions={k:old["regions"][k] for _,k in buckets}
    links=defaultdict(list)
    for region,items in old.get("links",{}).items():
        links[region].extend(item for item in items if item[1] in index and not disabled(domain(item[2]),table))
    seen=set()
    articles=set()
    for f in export_rows(export):
        t=utc(f[59])
        identity=int(f[0])
        if t not in index or (t<start and t not in recovered) or identity in seen:
            continue
        seen.add(identity)
        counts=totals[t]
        counts[1]+=1
        group=GROUPS.get(f[28])
        if not group:
            continue
        counts[2]+=1
        counts[3]+=int(group=="violence")
        region=f[54].strip() or f[53].strip()
        # One report per article, place and group. NumSources covers only the first
        # 15 minutes, so it can't show whether other outlets carried the story.
        report=(t,f[60] or identity,region,group)
        if report in articles:
            continue
        articles.add(report)
        counts[4]+=1
        if not region:
            counts[5]+=1
            continue
        parts=[p.strip() for p in f[52].split(",") if p.strip()]
        name,kind,x,y=regions.get(region,[region,None,None,None])
        # Hold the first point of the best available class for this active window.
        geo=int(f[51] or 0)
        if parts and (name==region or (geo in POINT_RANK and f[56] and f[57]
                                     and POINT_RANK[geo]>POINT_RANK[kind])):
            if geo in (3,4):
                name=", ".join(parts[1:]) if len(parts)>=3 else parts[-1]+", area not named"
            else:
                name=", ".join(parts) if geo in (2,5) else parts[-1]
        if geo in POINT_RANK and f[56] and f[57]:
            lon,lat=float(f[57]),float(f[56])
            s.point(lon,lat)
            if POINT_RANK[geo]>POINT_RANK[kind]:
                kind,x,y=geo,lon,lat
        regions[region]=[name,kind,x,y]
        bucket=buckets.setdefault((index[t],region),[0]*4)
        bucket[CATEGORIES.index(group)]+=1
        if domain(f[60]) and not disabled(domain(f[60]),table):
            links[region].append([int(f[33]),t,f[60],None])
    active={r for _,r in buckets}
    best={}
    for region in active:
        winners={}
        for item in sorted(links.get(region,[]),key=lambda a:(bool(publisher(domain(a[2]),table)),*a[:3]),reverse=True):
            winners.setdefault(domain(item[2]),item)
            if len(winners)==5:
                break
        if winners:
            best[region]=list(winners.values())
    state=envelope("gdelt_state.v1",now,last_slot=coverage["last_slot"],
                   gap_slots=coverage["gap_slots"],slots=[slot_name(t) for t in times],
                   totals=list(totals.values()),regions={k:regions[k] for k in active},
                   rows=[[i,k,*v] for (i,k),v in sorted(buckets.items())],links=best,news=[item for item in pool if not disabled(domain(item["url"]),table)])
    return fit_state(state)


def fit_state(state):
    if len(s.encode(state))+1<=STATE_CAP:
        return state
    for limit in (3,1):
        state["links"]={region:links[:limit] for region,links in state["links"].items()}
        state.pop("sha256",None)
        s.seal(state)
        if len(s.encode(state))+1<=STATE_CAP:
            print("State link limit per region:",limit)
            return state
    raise ValueError("GDELT state exceeds cap even at one link per region")


def display(state,table=None):
    table=directory(OUTLETS) if table is None else table
    latest=utc(state["last_slot"])
    times=[row[0] for row in state["totals"]]
    hours=Counter(23-(latest-t)//3600000 for t in times)
    counts=defaultdict(lambda:[0]*4)
    trends=defaultdict(lambda:[0 if hours[i]>=3 else None for i in range(24)])
    updated={}
    for i,region,*groups in state["rows"]:
        t=times[i]
        counts[region]=[a+b for a,b in zip(counts[region],groups)]
        hour=23-(latest-t)//3600000
        if hours[hour]>=3:
            trends[region][hour]+=sum(groups)
        updated[region]=t
    regions={k:[sum(v),v[3]] for k,v in counts.items()}
    raw,coded,violence,reports,unplaced=[sum(r[i] for r in state["totals"]) for i in range(1,6)]
    placed=sum(pair[0] for pair in regions.values())
    s.require(placed+unplaced==reports,"Incomplete GDELT state")
    events=[]
    for region in sorted(regions,key=lambda k:(-regions[k][0],k))[:150]:
        name,kind,x,y=state["regions"][region]
        point=s.point(x,y) if kind else dict(longitude=None,latitude=None)
        point["level"]="country" if kind==1 else "area"
        urls=[dict(url=url,title=title,outlet=outlet)
              for _,_,url,title in state["links"].get(region,[])
              if (outlet:=publisher(domain(url),table))][:3]
        # GDELT names each file about ten minutes ahead of the clock.
        stamp=s.stamp(min(updated[region],s.millis(state["generated_at"])))
        events.append(dict(id=region,name=name,title=name,total=regions[region][0],
                           groups=dict(zip(CATEGORIES,counts[region])),trend=trends[region],
                           urls=urls,occurred_at=stamp,updated_at=stamp,
                           url="https://www.gdeltproject.org/",**point))
    def pack(n):
        visible=events[:n]
        urls=[link for e in visible for link in e["urls"]]
        return envelope("conflict.v3",s.millis(state["generated_at"]),events=visible,region_totals=regions,
                        totals_window=[r[:5] for r in state["totals"]],total_events=raw,
                        conflict_events=coded,violence_events=violence,reports=reports,
                        unplaced_events=unplaced,slots_observed=len(times),last_slot=state["last_slot"],
                        gap_slots=state["gap_slots"],missing_slots=len(state["gap_slots"]),
                        omitted_regions=len(regions)-n,omitted_events=placed-sum(e["total"] for e in visible),
                        titled_links=sum(bool(link["title"]) for link in urls),total_links=len(urls))
    doc=pack(len(events))
    if len(s.encode(doc))+1>DISPLAY_CAP:
        doc=s.fit(pack,len(events),DISPLAY_CAP)
        s.require(len(s.encode(doc))+1<=DISPLAY_CAP,"Region totals exceed cap")
    return doc


def conflict(path,now,table=None):
    # Standalone, unslotted TSV fixtures.
    times={utc(f[59]) for f in rows(path,61)}
    last=max(times,default=now)
    return display(advance(path,now,dict(last_slot=slot_name(last-SLOT)),dict(last_slot=slot_name(last),gap_slots=[]),[],table),table)


OUTLETS=Path(__file__).with_name("outlets.json")


def directory(path):
    table=s.read(path)
    s.require(isinstance(table,dict),"Invalid directory")
    for host,entry in table.items():
        s.require(re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+",host)
                  and isinstance(entry,dict) and isinstance(entry.get("name"),str) and entry["name"].strip()
                  and isinstance(entry.get("on"),bool),"Invalid outlet")
    return table


def policy(host,table):
    while host:
        if host in table:
            return table[host]
        host=host.partition(".")[2]
    return {}


def disabled(host,table):
    return policy(host,table).get("on") is False


def publisher(host,table):
    rule=policy(host,table)
    return rule.get("name") if rule.get("on") else None


def story_key(url):
    parsed=urlsplit(url)
    query=[(k,v) for k,v in parse_qsl(parsed.query,keep_blank_values=True)
           if not k.lower().startswith(("utm_","at_"))
           and k.lower() not in {"fbclid","gclid","traffic_source"}]
    return domain(url),parsed.path.rstrip("/"),tuple(query)


def news(path,now,previous=None,coverage=None,table=None,links=None):
    table=directory(OUTLETS) if table is None else table
    wanted=defaultdict(list)
    for group in (links or {}).values():
        for link in group:
            if link[3] is None:
                wanted[link[1],link[2]].append(link)
    items=[dict(e) for e in (previous or {}).get("events",[]) if not disabled(domain(e["url"]),table)]
    for part in path if isinstance(path,list) else [path]:
        slot=utc(part.name[:14]) if part.name[:14].isdigit() else None
        for f in rows(part,27):
            url=f[4]
            host=domain(url)
            m=re.search(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>",f[26],re.I)
            if not m or not host or disabled(host,table):
                continue
            title=" ".join(re.sub(r"<[^>]*>","",html.unescape(html.unescape(m[1]))).split())[:200]
            if not title:
                continue
            # Join before theme filtering and title deduplication. A GKG file
            # can contain an earlier article date than its edition slot.
            for link in wanted.pop((slot or utc(f[1]),url),[]):
                link[3]=title
            tags={v.partition(",")[0] for v in (f[7]+";"+f[8]).upper().split(";")}
            topics=[k for k,v in TOPICS.items() if tags & v]
            if topics:
                seen=utc(f[1])
                if now<seen<=now+SLOT:
                    seen=now
                items.append(dict(title=title,url=url,domain=host,seen_at=s.stamp(seen),topics=topics))
    for item in items:
        item["outlet"]=publisher(domain(item["url"]),table)
    keep=[]
    urls=set()
    titles=set()
    counts=defaultdict(int)
    left={True:140,False:60}
    for item in sorted(items,key=lambda x:(bool(x["outlet"]),x["seen_at"],x["url"]),reverse=True):
        title=re.sub(r"[\W_]+","",item["title"].casefold())
        if not now-DAY<s.millis(item["seen_at"])<=now or not domain(item["url"]):
            continue
        listed=bool(item["outlet"])
        key=(listed,item["outlet"] or item["domain"])
        match=story_key(item["url"])
        if not left[listed] or counts[key]>=10 or match in urls or title in titles or not title:
            continue
        urls.add(match)
        titles.add(title)
        counts[key]+=1
        left[listed]-=1
        keep.append(item)
    return s.fit(lambda n:envelope("news.v2",now,events=keep[:n],**(coverage or {})),len(keep),200000)


def previous(folder,now):
    if folder is None:
        return None
    data=s.read(folder/"gdelt-state.json")
    digest=data.pop("sha256")
    s.require(s.seal(data)["sha256"]==digest and data["schema"]=="arok.gdelt_state.v1"
              and data["sequence"]<=now and len(s.encode(data))+1<=STATE_CAP,"Invalid previous state")
    return data


def publish(index,out,now,prior=None,outlets=OUTLETS):
    caps={"conflict":DISPLAY_CAP,"news":200000,"gdelt-state":STATE_CAP}
    try:
        table=directory(outlets)
        old=previous(prior,now)
        pairs,coverage=inputs(index,old)
        # Recreate the display even when a previous upload failed mid-batch.
        if old and old["last_slot"]==coverage["last_slot"]:
            state=dict(old)
            state["links"]={region:kept for region,links in old["links"].items()
                            if (kept:=[link for link in links if not disabled(domain(link[2]),table)])}
        else:
            state=advance([p["export"] for p in pairs],now,old,coverage,[],table)
        # Validate one optional edition at a time. A damaged ZIP never invalidates counts.
        editions_ok=[]
        for pair in pairs:
            if "gkg" not in pair:
                continue
            try:
                for row in rows(pair["gkg"],27):
                    utc(row[1])
                editions_ok.append(pair["gkg"])
            except (ValueError,OSError,OverflowError,zipfile.BadZipFile,RuntimeError,EOFError,zlib.error):
                continue
        headlines=news(editions_ok,s.millis(state["generated_at"]),
                       {"events":(old or {}).get("news",[])},coverage,table,state["links"])
        state.pop("sha256")
        state["news"]=headlines["events"]
        fit_state(s.seal(state))
        docs={"conflict":display(state,table),"news":headlines,"gdelt-state":state}
        if old and state["last_slot"]==old["last_slot"]:
            # Policy-only update. Keep the source timestamps and expiry unchanged.
            for doc in docs.values():
                doc.pop("sha256")
                doc["sequence"]=now if state["links"]!=old["links"] or state["news"]!=old["news"] else old["sequence"]
                s.seal(doc)
        for k,doc in docs.items():
            s.require(len(s.encode(doc))+1<=caps[k],"Oversized "+k)
    except (OSError,AttributeError,KeyError,TypeError,ValueError,OverflowError,zipfile.BadZipFile) as exc:
        def fail(_):
            raise ValueError("Input unavailable")
        for k in caps:
            try:
                s.publish(index,out/(k+".json"),fail)
            except ValueError:
                pass
        raise ValueError("GDELT collection rejected") from exc
    s.require(not (out/"outlets.json").resolve().is_relative_to(s.SITE),"Refusing site output")
    s.atomic(out/"outlets.json",s.encode(table)+b"\n")
    for k,doc in docs.items():
        s.publish(index,out/(k+".json"),lambda _:doc,cap=caps[k])


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--previous",type=Path)
    parser.add_argument("--generated",type=int,required=True)
    parser.add_argument("--plan",action="store_true")
    parser.add_argument("--gkg-plan",action="store_true")
    a=parser.parse_args()
    if a.plan or a.gkg_plan:
        latest,slots,_=plan(a.source,previous(a.previous,a.generated))
        for t in editions(latest,slots) if a.gkg_plan else slots:
            print(slot_name(t))
    else:
        publish(a.source,a.output,a.generated,a.previous)
