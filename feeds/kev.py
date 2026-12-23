"""Offline CISA KEV catalog additions."""
from datetime import date, timedelta
import re
import snapshot as s

FIELDS = ("cveID","vendorProject","product","vulnerabilityName","dateAdded",
          "shortDescription","requiredAction","dueDate","knownRansomwareCampaignUse")


def normalize(path, now):
    doc=s.read(path)
    rows=doc["vulnerabilities"]
    s.require(isinstance(rows,list) and len(rows)==doc["count"],"Incomplete KEV catalog")
    today=date.fromisoformat(s.stamp(now)[:10])
    items={}
    for row in rows:
        day=date.fromisoformat(row["dateAdded"])
        if not today-timedelta(days=30)<day<=today:
            continue
        cve=row["cveID"]
        s.require(re.fullmatch(r"CVE-\d{4}-\d{4,}",cve),"Bad CVE")
        items[cve]={k:row[k] for k in FIELDS}
    records=sorted(items.values(),key=lambda v:(v["dateAdded"],v["cveID"]),reverse=True)
    return s.fit(lambda n:s.seal(dict(schema="arok.kev.v1",source="CISA KEV catalog",
        sequence=now,generated_at=s.stamp(now),expires_at=s.stamp(now+28800000),
        count=doc["count"],dateReleased=doc["dateReleased"],added30=len(records),
        added7=sum(r["dateAdded"]>(today-timedelta(days=7)).isoformat() for r in records),
        events=records[:n])),len(records),100000)


if __name__=="__main__":
    s.cli(normalize,100000)
