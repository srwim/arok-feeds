import xml.etree.ElementTree as ET
import snapshot as s

SOURCE="Global Disaster Alert and Coordination System, GDACS"


def normalize(path,generated):
    try:
        root=ET.fromstring(path.read_bytes())
    except ET.ParseError as exc:
        raise ValueError("Bad RSS") from exc
    channel=root.find("channel")
    s.require(root.tag=="rss" and channel is not None,"Missing RSS channel")
    items=[]
    for item in channel.findall("item"):
        p={child.tag.split("}")[-1]:(child.text or "").strip() for child in item}
        level=p["alertlevel"].lower()
        s.require(level in ("green","orange","red"),"Unknown GDACS level")
        if "point" in p:
            y,x=map(float,p["point"].split())
        else:
            y,x=float(p["lat"]),float(p["long"])
        kind=p["eventtype"]
        detail=dict(event_type=kind,alert_level=level,country=p["country"],
                    episode=p.get("episodeid"),start=s.stamp(s.millis(p["fromdate"])),
                    end=s.stamp(s.millis(p["todate"])))
        items.append(s.event(kind+p["eventid"],p["title"],kind,p["fromdate"],p["pubDate"],
                             p["link"],SOURCE,detail,**s.point(x,y)))
    return s.envelope("gdacs",SOURCE,generated,20,s.latest(items))


if __name__=="__main__":
    s.cli(normalize)
