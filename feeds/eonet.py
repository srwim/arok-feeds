import snapshot as s

SOURCE="NASA EONET"


def normalize(path,generated):
    records=s.read(path)["events"]
    s.require(isinstance(records,list),"Missing events")
    closed=set()
    events=[]
    for e in records:
        if e.get("closed"):
            closed.add(e["id"])
            continue
        g=max(e["geometry"],key=lambda row:s.millis(row["date"]))
        sources=[dict(name=src["id"],url=src["url"]) for src in e["sources"]]
        cats=[c["title"] for c in e["categories"]]
        events.append(s.event(e["id"],e["title"],", ".join(cats),g["date"],g["date"],
                              e["link"],SOURCE,dict(categories=cats,sources=sources),**s.shape(g)))
    return s.envelope("eonet",SOURCE,generated,120,[e for e in s.latest(events) if e["id"] not in closed])


if __name__=="__main__":
    s.cli(normalize)
