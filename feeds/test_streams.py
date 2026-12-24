import json
from pathlib import Path
import re
import tempfile
import unittest
import streams

NOW = 1798113600000
SKY, FOX = streams.CHANNELS


def video(key, channel=SKY, start="2026-10-28T08:10:52Z", live="live", details=None, **status):
    return dict(id=key, snippet=dict(channelId=channel, liveBroadcastContent=live),
                status=dict(dict(embeddable=True, privacyStatus="public"), **status),
                liveStreamingDetails=dict(actualStartTime=start) if details is None else details)


class Streams(unittest.TestCase):
    def file(self, items):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)/"in.json"
        path.write_text(json.dumps(dict(items=items)), "utf8")
        return path

    def pick(self, *items):
        return {e["id"]: e["video"] for e in streams.normalize(self.file(items), NOW)["events"]}

    def test_longest_running_wins(self):
        self.assertEqual(self.pick(video("morningshow", start="2026-12-24T06:00:00Z"), video("mainstream1"),
                                   video("foxmain1234", FOX, "2026-03-12T22:53:41Z")),
                         {SKY: "mainstream1", FOX: "foxmain1234"})

    def test_unusable_streams_are_skipped(self):
        good = video("mainstream1", start="2026-12-24T06:00:00Z")
        for bad in (video("privatexxxx", privacyStatus="private"), video("unlistedxxx", privacyStatus="unlisted"),
                    video("noembedxxxx", embeddable=False), video("upcomingxxx", live="upcoming"),
                    video("endedxxxxxx", live="none"), video("nostartxxxx", details={}),
                    video("overxxxxxxx", details=dict(actualStartTime="2026-01-01T00:00:00Z", actualEndTime="2026-01-02T00:00:00Z")),
                    video("futurexxxxx", start="2027-01-01T00:00:00Z"), video("strangerxxx", "UCsomeoneelse")):
            with self.subTest(bad["id"]):
                self.assertEqual(self.pick(bad, good), {SKY: "mainstream1"})
                with self.assertRaises(ValueError):
                    self.pick(bad)

    def test_file(self):
        snap = streams.normalize(self.file([video("mainstream1")]), NOW)
        self.assertEqual((snap["schema"], snap["generated_at"], snap["expires_at"]),
                         ("arok.streams.v1", "2026-12-24T12:00:00.000Z", "2026-12-31T12:00:00.000Z"))
        self.assertEqual(snap["events"], [dict(id=SKY, video="mainstream1", started_at="2026-10-28T08:10:52.000Z")])

    def test_ids(self):
        search = [self.file([dict(id=dict(videoId=v)) for v in vs]) for vs in (["mainstream1", "53SxFKpbKDE"], [])]
        self.assertEqual(streams.ids(search), [*streams.CHANNELS.values(), "mainstream1"])
        with self.assertRaises(ValueError):
            streams.ids([self.file([dict(id=dict(videoId="a&key=b"))])])

    def test_page_has_the_same_channels(self):
        page = Path(__file__).parents[1]/"vigil/live.js"
        if not page.exists():
            self.skipTest("public copy")
        rows = re.findall(r"\['(UC[\w-]+)','[^']+',\w+,'([\w-]{11})'", page.read_text("utf8"))
        self.assertEqual(dict(rows), streams.CHANNELS)


if __name__ == "__main__":
    unittest.main()
