"""One VIIRS world CSV. Each row counts, including co-located detections."""
import csv
from math import floor
import snapshot as s

SOURCE="NASA FIRMS"
CAP=500000


def normalize(path,generated):
    cells={}
    with path.open(encoding="utf-8-sig",newline="") as f:
        rows=csv.DictReader(f)
        s.require(set(rows.fieldnames or []) >= {"longitude","latitude","acq_date","acq_time","frp"},"Missing CSV columns")
        for row in rows:
            x,y=float(row["longitude"]),float(row["latitude"])
            s.point(x,y)
            i,j=min(359,floor(x*2)),min(179,floor(y*2))
            t=row["acq_time"].zfill(4)
            when=s.millis(row["acq_date"]+"T"+t[:2]+":"+t[2:]+":00Z")
            frp=s.number(float(row["frp"]),0,1e9)
            count,peak,last=cells.get((i,j),(0,0,0))
            cells[i,j]=count+1,max(peak,frp),max(last,when)
    events=[]
    for (i,j),(count,peak,last) in cells.items():
        events.append(s.event(f"{i}:{j}",f"{count} thermal detection" + ("s" if count!=1 else ""),"fire",last,last,
                      "https://firms.modaps.eosdis.nasa.gov/map/",SOURCE,
                      dict(count=count,max_frp=peak,latest=s.stamp(last)),**s.point(i/2+.25,j/2+.25)))
    events.sort(key=lambda e:(e["detail"]["count"],e["updated_at"],e["id"]),reverse=True)
    def pack(n):
        return s.seal(dict(schema="arok.firms.v1",source=SOURCE,sequence=generated,
                      generated_at=s.stamp(generated),expires_at=s.stamp(generated+3600000),
                      total_cells=len(events),total_detections=sum(e["detail"]["count"] for e in events),
                      events=events[:n]))
    return s.fit(pack,len(events),CAP)


if __name__=="__main__":
    s.cli(normalize,CAP)
