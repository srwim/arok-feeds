import snapshot as s

SOURCE="U.S. National Weather Service"
CAP=600000


def normalize(path,generated):
    doc=s.read(path)
    s.require(doc["type"]=="FeatureCollection" and isinstance(doc["features"],list),"Invalid NWS feed")
    items=[]
    for f in doc["features"]:
        p=f["properties"]
        url=f["id"]
        identity=p.get("id",url)
        detail=dict(event=p["event"],severity=p["severity"],urgency=p["urgency"],
                    area=p["areaDesc"],effective=s.stamp(s.millis(p["effective"])),
                    expires=s.stamp(s.millis(p["expires"])),message=p.get("messageType","Alert"))
        items.append(s.event(identity,p["event"],"weather",p["effective"],p["sent"],url,
                             SOURCE,detail,**s.shape(f.get("geometry"))))
    events=[e for e in s.latest(items) if e["detail"]["message"]!="Cancel"
            and e["detail"]["expires"]>s.stamp(generated)]
    def pack(n):
        return s.seal(dict(schema="arok.nws.v1",source=SOURCE,sequence=generated,
                           generated_at=s.stamp(generated),expires_at=s.stamp(generated+600000),
                           total_alerts=len(events),events=events[:n]))
    if len(s.encode(pack(len(events))))+1>CAP:
        for e in reversed(events):
            if e.pop("geometry",None):
                e["detail"]["shape_omitted"]=True
    return s.fit(pack,len(events),CAP)


if __name__=="__main__":
    s.cli(normalize,CAP)
