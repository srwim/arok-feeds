from pathlib import Path
import hashlib
import json
import tempfile
import unittest
import usgs

FIX = Path(__file__).parent / "fixtures"
SOURCE = FIX/"revisions.geojson"
NOW = 1767225600000


class Earthquakes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)/"output"/"earthquakes.json"
        self.status = self.out.with_name(self.out.name+".status.json")
        self.doc = json.loads(SOURCE.read_bytes())

    def publish(self, source=SOURCE, **kw):
        return usgs.publish(source, self.out, now_ms=NOW+10000, **kw)

    def test_revisions_and_order(self):
        snap = self.publish()
        self.assertEqual([(e["id"],e["magnitude"]) for e in snap["events"]], [("b",5.1),("a",4.5)])
        self.doc["features"].reverse()
        self.assertEqual(usgs.normalize(self.doc), snap)
        self.assertEqual([e["id"] for e in self.publish(minimum=5)["events"]], ["b"])

    def test_stable_bytes_and_hash(self):
        self.publish()
        data = self.out.read_bytes()
        snap = usgs.publish(SOURCE,self.out,now_ms=NOW+120000)
        self.assertEqual(data,self.out.read_bytes())
        digest = snap.pop("sha256")
        self.assertEqual(hashlib.sha256(usgs.encode(snap)).hexdigest(),digest)
        self.assertEqual(snap["expires_at"],"2026-01-01T00:30:00.000Z")

    def test_withdrawals_win_ties(self):
        item = self.doc["features"][0]
        self.doc["features"].append(dict(id=item["id"],type="Feature",
            properties=dict(updated=item["properties"]["updated"],status="deleted")))
        self.doc["metadata"]["count"]+=1
        self.assertEqual([e["id"] for e in usgs.normalize(self.doc)["events"]],["b"])
        self.doc["features"].reverse()
        self.assertEqual([e["id"] for e in usgs.normalize(self.doc)["events"]],["b"])

    def test_global(self):
        doc = json.loads(SOURCE.with_name("global.geojson").read_bytes())
        snap = usgs.normalize(doc)
        self.assertEqual(snap["schema"], "arok.earthquakes.v2")
        self.assertEqual(len(snap["events"]), 20)
        self.assertEqual(snap["events"][0]["magnitude"], 6.8)
        self.assertTrue(all(e["url"].endswith(e["id"]) for e in snap["events"]))
        self.assertFalse({"synthetic20","synthetic21"} & {e["id"] for e in snap["events"]})
        doc["features"][0]["properties"]["url"] = "javascript:bad"
        with self.assertRaises(ValueError):
            usgs.normalize(doc)

    def test_empty(self):
        self.assertEqual(self.publish(FIX/"empty.geojson")["events"],[])
        self.assertFalse(json.loads(self.status.read_bytes())["stale"])
        self.doc["features"]=[]
        with self.assertRaises(ValueError):
            usgs.normalize(self.doc)

    def test_outage_malformed_and_recovery(self):
        self.publish()
        good=self.out.read_bytes()
        for src in (FIX/"missing", FIX/"malformed.geojson"):
            with self.assertRaises(ValueError):
                self.publish(src)
            self.assertEqual(self.out.read_bytes(),good)
            self.assertTrue(json.loads(self.status.read_bytes())["stale"])
        self.publish()
        self.assertFalse(json.loads(self.status.read_bytes())["stale"])

    def test_stale_and_late(self):
        self.publish()
        good=self.out.read_bytes()
        old=self.out.parent/"old.json"
        doc=json.loads((FIX/"empty.geojson").read_bytes())
        doc["metadata"]["generated"]-=1000
        old.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError,"Out-of-order"):
            self.publish(old)
        with self.assertRaisesRegex(ValueError,"Expired"):
            usgs.publish(SOURCE,self.out,now_ms=NOW+usgs.TTL_MS,require_fresh=True)
        self.assertEqual(self.out.read_bytes(),good)
        self.assertTrue(json.loads(self.status.read_bytes())["stale"])

    def test_bad_input(self):
        for value in ("", "{", "null", "[]"):
            bad=self.out.parent.parent/"bad.json"
            bad.write_text(value)
            with self.assertRaises(ValueError):
                self.publish(bad)
            self.assertFalse(self.out.exists())
        self.doc["features"][0]["geometry"]["coordinates"][0]=200
        with self.assertRaises(ValueError):
            usgs.normalize(self.doc)

    def test_no_site_writes(self):
        for target in (usgs.SITE/"dist"/"data.json",usgs.SITE/"public"/"data.json",SOURCE):
            with self.assertRaises(ValueError):
                usgs.publish(SOURCE,target,now_ms=NOW)

