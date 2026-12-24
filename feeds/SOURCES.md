# Meridian and Vigil data sources: terms, attribution and limits (M0)

Checked by Claude on 2026-12-20 for the Vigil spec (vigil/SPEC.md). An adapter may be built only for a source marked **Cleared**. Re-check a source's terms page before enabling its live workflow at migration.

## Summary

| Source | Layer | Access | Rate limit / cadence | Attribution text | Status |
|---|---|---|---|---|---|
| USGS earthquake summary feed | Earthquakes M4.5+ | Open, no key | Feeds "updated every minute"; Vigil polls every 10 min | "Data: U.S. Geological Survey" | **Cleared** (built: pilot) |
| NASA FIRMS area API | Active fires | Free MAP_KEY by email (Robert) | 5,000 transactions per 10 min per key; each day of range counts as one; Vigil: 1 world request, day_range 1, every 30 min | "Fire data: NASA FIRMS" | **Cleared** once Robert has the key |
| NWS alerts API | US weather alerts | Open; User-Agent header required, requests without one are blocked | Limit unpublished, "generous"; retry after a few seconds on error; Vigil: every 5 min | "Alerts: U.S. National Weather Service" | **Cleared** |
| GDACS | Global disaster alerts | Open RSS and API | Popular feeds "updated every 6 minutes"; Vigil: every 10 min | "Global Disaster Alert and Coordination System, GDACS" (CC BY 4.0, European Union) | **Cleared** |
| NASA EONET v3 | Natural events | Open API, no key | Separate rate pool from api.nasa.gov; Vigil: hourly | "Natural events: NASA EONET" plus each event's own source | **Cleared** |
| CelesTrak GP (OMM JSON) | Orbital objects | Open, no key | Groups refresh about every 2 hours; re-downloading sooner returns HTTP 403; stop on any error; Vigil: small groups only, every 6 h | "Orbital data: CelesTrak" | **Cleared** with limits |
| X API (pay-per-use) | Official updates (proposed) | Paid developer account | $0.005 per post read; display rules; deletions honored within 24 h | Per X Display Requirements | **Skipped** (Robert, 2026-12-20) |
| NASA/JPL CNEOS close approaches + Sentry (for Meridian, not Vigil) | Near-Earth objects | Open, no key; no stated limits or terms | Meridian: once a day | "Close approaches: NASA/JPL CNEOS" | **Cleared** (re-check terms at migration) |
| GDELT 2.0 events + GKG (Vigil conflict map, news feed, Tension) | Conflict, news | Open, no key; commercial use, rehosting and republishing allowed with citation and link | 15 min (one job, both files) | "Conflict and news data: The GDELT Project" linking https://www.gdeltproject.org/ | **Cleared** |
| CISA Known Exploited Vulnerabilities (Vigil cyber panel) | Cyber | Open, no key; CC0 | 4 h | "Exploited vulnerabilities: CISA KEV catalog" | **Cleared** |
| Defcon Level | Tension reference | No API, no reuse terms | n/a | Link only | **Link out only** |
| ACLED, gpsjam.org | Conflict, GPS interference | Account and licence; third-party site | n/a | Link only | **Link out only** |

## Per-source notes

### USGS earthquakes
- Feed: `https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson` (M4.5+, past day). It replaces `all_day.geojson` in the draft workflow: same events at 4.5+, much smaller. Keep the local minimum filter as a safety check.
- The documentation page says the feeds are "Updated every minute" and are "intended to be used as a programatic interface for applications". It states no copyright or rate limit; USGS-authored data is generally public domain (check the USGS policies page at migration).
- Source: https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php

### NASA FIRMS (fires)
- Endpoint: `/api/area/csv/[MAP_KEY]/[SOURCE]/[AREA_COORDINATES]/[DAY_RANGE]`, world area `-180,-90,180,90`, DAY_RANGE 1, source `VIIRS_NOAA20_NRT` (plus `VIIRS_SNPP_NRT` if a second call fits the budget).
- The MAP_KEY is free by email and arrives by email. Store it only as the GitHub secret `FIRMS_MAP_KEY`; never commit it or print it in logs.
- Limit: 5,000 transactions per 10-minute interval, with larger requests counting as multiple. Vigil uses about 2 per 30 minutes.
- Display note: a detection is a thermal anomaly, not a confirmed wildfire; it includes industrial heat and volcanic activity. Say so in the layer's source panel.
- Sources: https://firms.modaps.eosdis.nasa.gov/api/area/csv, https://firms.modaps.eosdis.nasa.gov/api/map_key, FIRMS 2025 Q&A (NASA Applied Sciences).

### NWS alerts
- Endpoint: `https://api.weather.gov/alerts/active` (GeoJSON).
- Send `User-Agent: (arok.ai Vigil, <contact>)`. Robert picks the contact address; it is not a secret.
- The rate limit isn't published. On error, back off and retry once after a few seconds; never retry in a loop.
- Coverage is the US only, and the layer says so. NWS data is US government work.
- Source: https://www.weather.gov/documentation/services-web-api

### GDACS
- Feed: `https://www.gdacs.org/xml/rss_7d.xml` (or the GDACS API). Alerts are colour levels (green, orange, red) per event, with the event type.
- Licence in the feed: "European Union (CC BY 4.0), reuse is allowed, provided appropriate credit to GDACS is given". The API quickstart asks to acknowledge "Global Disaster Alert and Coordination System, GDACS".
- The GDACS disclaimer disclaims liability for any damage or loss from use. Vigil's "not a warning service" notice covers this; link the GDACS terms in the source panel.
- Sources: https://gdacs.org/feed_reference.aspx, https://www.gdacs.org/documents/2025/GDACS_Terms_of_use_Mar_25.pdf, GDACS API quickstart v1.

### NASA EONET
- Endpoint: `https://eonet.gsfc.nasa.gov/api/v3/events?status=open` (GeoJSON variant at `/api/v3/events/geojson`). Categories include wildfires, severeStorms, volcanoes, floods and seaLakeIce.
- EONET aggregates other sources (InciWeb, JTWC and others). Each event lists its sources; show them and link each.
- Overlap: EONET wildfires overlap FIRMS, and EONET storms overlap GDACS. Count each layer separately in Pulse, and say in the panel that some events appear in more than one layer.
- Source: https://eonet.gsfc.nasa.gov/docs/v3

### CelesTrak
- Query: `https://celestrak.org/NORAD/elements/gp.php?GROUP=<group>&FORMAT=JSON`. Use small groups only, for example `stations` and `visual`; never the full active catalogue.
- Usage policy:
  - Don't re-download a group within its roughly 2-hour update cycle; CelesTrak returns 403 if you do.
  - Larger data sets are being limited.
  - Stop on any HTTP error.

  Vigil fetches every 6 hours, one request per group, with no retries on 403.
- Positions are SGP4 predictions from the elements. Label them "predicted from elements, epoch age N h", never as observed positions.
- Sources: https://celestrak.org/usage-policy.php, https://celestrak.org/NORAD/documentation/gp-data-formats.php

### NASA/JPL CNEOS (Meridian close approaches)
- Endpoints: `https://ssd-api.jpl.nasa.gov/cad.api` (close approaches; defaults: next 60 days, within 0.05 au; Meridian asks for 20 LD) and `https://ssd-api.jpl.nasa.gov/sentry.api` (Sentry summary list).
- No key. The doc page states no rate limit or usage terms; the response signature names the source "NASA/JPL SBDB Close Approach Data API". NASA/JPL work; credit "NASA/JPL CNEOS".
- `diameter` is often null; show an estimate from absolute magnitude H and label it. Times are TDB. Distances are predictions.
- Shown in Meridian only; not part of Vigil or Planet Pulse.
- Sources: https://ssd-api.jpl.nasa.gov/doc/cad.html, https://ssd-api.jpl.nasa.gov/doc/sentry.html

### GDELT (Vigil: conflict map, breaking news, Tension)
- Terms: GDELT datasets are "available for unlimited and unrestricted use for any academic, commercial, or governmental use of any kind without fee"; you may "redistribute, rehost, republish, and mirror" them, provided any use or redistribution includes a citation to the GDELT Project and a link to https://www.gdeltproject.org/.
- Access: `http://data.gdeltproject.org/gdeltv2/lastupdate.txt` lists the newest 15-minute files (events export, mentions, GKG). Use the raw files; third parties report the DOC API often refuses requests, so don't depend on it.
- Conflict: events export, CAMEO root codes 14 (protest), 15 (force posture), 17 (coerce), 18 (assault), 19 (fight), 20 (unconventional mass violence); geolocated by ActionGeo. Machine-coded from news: duplicates, misgeocoding and English-language bias are expected. Aggregate by region and show change against a 30-day normal; never present single events as verified.
- News: GKG page titles and URLs filtered by theme. Show headline, outlet, time and link only; no article text or images. Theme names to validate against the GKG theme list at migration.
- Sources: https://www.gdeltproject.org/about.html, https://www.gdeltproject.org/data.html

### CISA KEV (Vigil cyber panel)
- Feed: `https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json` (mirror: github.com/cisagov/kev-data). Fields include cveID, vendorProject, product, vulnerabilityName, dateAdded, shortDescription, requiredAction, dueDate, knownRansomwareCampaignUse.
- Licence: CC0 (public domain). Credit "CISA KEV catalog" with a link to https://www.cisa.gov/kev.
- Not geolocated: panel only, not a map layer.

### YouTube Data API (Vigil: Watch live)
- Use: every two hours, find the main live stream of Sky News and LiveNOW from FOX. Their channel addresses fail because they run several streams at once. Every other channel works without it.
- Endpoints: `search.list` (one call per channel) and `videos.list` (one call). Search has its own limit of 100 calls a day. The worker and GitHub's backup timer together use 48.
- Key: `YOUTUBE_API_KEY`, a GitHub secret, restricted in Google Cloud to YouTube Data API v3. It is sent as a header.
- Stored: channel ID, video ID and start time only, replaced on every run and expiring after seven days. YouTube's terms and Google's privacy policy are linked in Vigil's method.
- Source: https://developers.google.com/youtube/v3/determine_quota_cost

### Not used (Vigil)
- ACLED: commercial entities need a corporate licence; data updates weekly. Link out only.
- OpenSky Network: live API is for research and non-commercial use. Not used.
- AIS ship tracking: needs a live server connection. Not in v1.
- Reddit: not readable from Claude's tools; references from r/osinttools were reviewed through the dashboards' own sites.

## X (x.com) news: skipped

Robert decided on 2026-12-20 to skip X: no ingest, links or embeds. The official agency feeds above carry the same information. The assessment is kept for the record.

- **Cost:** pay-per-use, $0.005 per post read, with credits bought up front. At about 20 accounts and 200 new posts a day, that's about $1 a day, plus re-checks of displayed posts for deletions. That estimate is a guess and needs measuring.
- **Display:** posts must be shown unmodified with the author, @handle, timestamp and X logo, linking to the post and profile (X Display Requirements). X's own embed widget would bring a third-party script and cookies, which Vigil's principles rule out, so Vigil would render posts itself, following those rules.
- **Deletion:** X content must be deleted within 24 hours when it's deleted or suspended on X. The collector must re-check every post it publishes and drop removed ones.
- **Use-case review:** X reviews the planned use. Its restricted uses include tracking and monitoring of users or sensitive events. Vigil should therefore follow a fixed list of official accounts on hazard topics, never keyword or people searches.
- **Reliability:** "reliable" should mean official agencies (geological surveys, weather services, space agencies, civil protection), not news outlets, in the first version. News outlets need an editorial policy and correction handling first.
- Sources: https://docs.x.com/x-api/getting-started/pricing, https://docs.x.com/developer-terms/display-requirements, https://docs.x.com/developer-guidelines, https://docs.x.com/developer-terms/restricted-use-cases

## Secrets and identifiers needed at migration (Robert)
- `FIRMS_MAP_KEY` (GitHub secret).
- `YOUTUBE_API_KEY` (GitHub secret), for the Watch live lookup.
- NWS User-Agent contact string (a repository variable, not secret).
- FTPS secrets already listed in the migration checklist.
