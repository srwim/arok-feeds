import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import snapshot as s
import firms, nws, gdacs, eonet, celestrak

FIX=Path(__file__).parent/"fixtures"
NOW=1797818400000
EMPTY={firms:"latitude,longitude,acq_date,acq_time,frp\n",
       nws:'{"type":"FeatureCollection","features":[]}',
       gdacs:"<rss><channel/></rss>",eonet:'{"events":[]}',celestrak:"[]"}


def fixture(m):
    return next(FIX.glob("synthetic-"+m.__name__+"*"))


class Layers(unittest.TestCase):
    def test_replay_order_empty_removal_outage_malformed(self):
        for m in EMPTY:
            with self.subTest(layer=m.__name__), tempfile.TemporaryDirectory() as folder:
                output=Path(folder)/"published.json"
                status=output.with_name(output.name+".status.json")
                def run(path,now=NOW):
                    return s.publish(path,output,lambda p:m.normalize(p,now),now_ms=now,
                                     cap=getattr(m,"CAP",300000))
                snap=run(fixture(m))
                original=output.read_bytes()
                self.assertTrue(snap["events"])
                self.assertLessEqual(len(original),getattr(m,"CAP",300000))
                self.assertEqual(len({e["id"] for e in snap["events"]}),len(snap["events"]))
                order=[(e["detail"].get("count",0),e["occurred_at"]) for e in snap["events"]]
                self.assertEqual(order,sorted(order,reverse=True))
                run(fixture(m))
                self.assertEqual(original,output.read_bytes())
                bad=Path(folder)/"bad"
                def write(text):
                    if m==celestrak:
                        bad.mkdir(exist_ok=True)
                        for group in m.GROUPS:
                            (bad/(group+".json")).write_text(text)
                    else:
                        bad.write_text(text)
                for data in (None,"malformed"):
                    if data:
                        write(data)
                    with self.assertRaises(ValueError):
                        run(bad)
                    self.assertTrue(s.read(status)["stale"])
                    self.assertEqual(output.read_bytes(),original)
                write(EMPTY[m])
                self.assertEqual(run(bad,NOW+1)["events"],[])
                self.assertFalse(s.read(status)["stale"])

    def test_firms(self):
        events=firms.normalize(fixture(firms),NOW)["events"]
        self.assertEqual(sum(e["detail"]["count"] for e in events),5)
        self.assertEqual(events[0]["detail"],dict(count=3,max_frp=22,latest="2026-12-21T01:14:00.000Z"))
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"many.csv"
            p.write_text(EMPTY[firms]+"".join(f"{i//600},{i%600/2-150},2026-12-21,0100,1\n" for i in range(12000)))
            snap=firms.normalize(p,NOW)
            self.assertEqual(snap["total_detections"],12000)
            self.assertLessEqual(len(s.encode(snap))+1,firms.CAP)

    def test_nws(self):
        rows=nws.normalize(fixture(nws),NOW)["events"]
        self.assertEqual(len(rows),2)
        self.assertNotIn("geometry",rows[0])
        ring=rows[1]["geometry"]["coordinates"][0][0]
        self.assertEqual(ring,[[-89,29],[-87,29],[-87,31],[-89,31],[-89,29]])
        self.assertLess(abs(29.004-ring[0][1]),.01)
        self.assertEqual(rows[1]["detail"]["expires"],"2026-12-21T04:00:00.000Z")

    def test_gdacs(self):
        rows=gdacs.normalize(fixture(gdacs),NOW)["events"]
        self.assertEqual({r["id"]:r["detail"]["alert_level"] for r in rows},
                         {"FL1":"red","FL2":"orange","FL3":"green"})

    def test_eonet(self):
        e,=eonet.normalize(fixture(eonet),NOW)["events"]
        self.assertEqual(e["longitude"],15)
        self.assertEqual(e["id"],"synthetic1")
        self.assertTrue(e["detail"]["sources"])

    def test_eonet_real_faults(self):
        # Seen live 2026-12-23: mistyped coordinates, and thousands of fires never closed.
        doc=json.loads(fixture(eonet).read_text("utf-8-sig"))
        good=doc["events"][0]
        def row(i,date="2026-12-20T00:00:00Z",xy=(15,37)):
            return dict(good,id="t%d"%i,geometry=[dict(type="Point",coordinates=list(xy),date=date)])
        def run(rows):
            with tempfile.TemporaryDirectory() as folder:
                path=Path(folder)/"in.json"
                path.write_text(json.dumps(dict(events=rows)))
                return [e["id"] for e in eonet.normalize(path,NOW)["events"]]
        old=[row(i,"2026-06-01T00:00:00Z") for i in range(100,7300)]
        bad=[row(1,xy=(189,7)),row(2,xy=(14,200)),row(3,xy=(None,1)),dict(row(4),geometry=[]),
             dict(row(5),sources=None)]
        with patch("builtins.print"):
            self.assertEqual(sorted(run(old+bad+[row(6),row(7)])),["t6","t7"])
            with self.assertRaises(ValueError):
                run(bad+[row(6)])
        self.assertEqual(run([row(1,"2026-11-21T01:59:59Z"),row(2,"2026-11-21T02:00:01Z")]),["t2"])

    def test_no_retry(self):
        calls=[]
        def fail(group):
            calls.append(group)
            raise HTTPError("offline",403,"Forbidden",{},None)
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)/"orb.json"
            snap=s.publish(fixture(celestrak),out,lambda p:celestrak.normalize(p,NOW),now_ms=NOW)
            self.assertEqual(snap["events"][0]["occurred_at"],"2026-12-21T01:00:00.000Z")
            original=out.read_bytes()
            with self.assertRaises(ValueError):
                s.publish(fixture(celestrak),out,lambda p:celestrak.collect(fail,NOW),now_ms=NOW)
            self.assertEqual(out.read_bytes(),original)
            self.assertTrue(s.read(Path(folder)/"orb.json.status.json")["stale"])
            self.assertEqual(calls,["stations"])
