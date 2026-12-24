"""Current main live stream of the channels whose permanent live address fails.

A channel's own address works unless it runs several streams at once. These always do.
"""
import re
import sys
from pathlib import Path
import snapshot as s

# Channel: the stream known when this was written. Checked every run beside whatever search finds,
# because search sometimes misses a stream that is live. vigil/live.js holds the same pairs.
CHANNELS = {"UCoMdktPbSTixAyNGwb-UYkQ": "53SxFKpbKDE",   # Sky News
            "UCJg9wBPyKMNA5sRDnvzmkdg": "C96oohpWBGw"}   # LiveNOW from FOX
VIDEO = re.compile(r"[\w-]{11}", re.ASCII)


def ids(paths):
    found = [i["id"]["videoId"] for p in paths for i in s.read(p)["items"]]
    s.require(all(VIDEO.fullmatch(v) for v in found), "Bad video id")
    return list(dict.fromkeys([*CHANNELS.values(), *found]))[:50]


def normalize(path, now):
    best = {}
    for item in s.read(path)["items"]:
        info, live = item["snippet"], item.get("liveStreamingDetails", {})
        channel, video = info["channelId"], item["id"]
        s.require(VIDEO.fullmatch(video), "Bad video id")
        if (channel not in CHANNELS or info["liveBroadcastContent"] != "live"
                or item["status"].get("embeddable") is not True or item["status"].get("privacyStatus") != "public"
                or "actualStartTime" not in live or "actualEndTime" in live):
            continue
        # The round-the-clock stream is the one that has run longest; the others are single shows.
        started = s.millis(live["actualStartTime"])
        if started <= now and (channel not in best or (started, video) < best[channel]):
            best[channel] = (started, video)
    # Nothing found is a failure, so the last good file stays up. One missing channel is not.
    s.require(best, "No live stream found")
    return s.envelope("streams", "YouTube Data API", now, 7*24*60,
                      [dict(id=c, video=v, started_at=s.stamp(t)) for c, (t, v) in sorted(best.items())])


if __name__ == "__main__":
    if sys.argv[1] == "--ids":
        print(",".join(ids(map(Path, sys.argv[2:]))))
    else:
        s.cli(normalize, 5000)
