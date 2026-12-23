import snapshot as s

SOURCE="NASA EONET"
# EONET leaves thousands of old wildfires open. Show events updated in the last 30 days.
WINDOW=30*86400000


def normalize(path,generated):
    records=s.read(path)["events"]
    s.require(isinstance(records,list),"Missing events")
    closed=set()
    events=[]
    skipped=0
    for e in records:
        if e.get("closed"):
            closed.add(e["id"])
            continue
        # One mistyped record must not reject the rest.
        try:
            g=max(e["geometry"],key=lambda row:s.millis(row["date"]))
            place=s.shape(g)
            if s.millis(g["date"])<=generated-WINDOW:
                continue
            sources=[dict(name=src["id"],url=src["url"]) for src in e["sources"]]
            cats=[c["title"] for c in e["categories"]]
            events.append(s.event(e["id"],e["title"],", ".join(cats),g["date"],g["date"],
                                  e["link"],SOURCE,dict(categories=cats,sources=sources),**place))
        except (ValueError,TypeError,KeyError):
            skipped+=1
    if skipped:
        print("EONET records skipped:",skipped)
    s.require(skipped*2<=len(records),"Most EONET records are invalid")
    return s.envelope("eonet",SOURCE,generated,120,[e for e in s.latest(events) if e["id"] not in closed])


if __name__=="__main__":
    s.cli(normalize)
