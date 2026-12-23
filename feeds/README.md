# Local feed intake

Run from the portfolio root with Python 3.12 (minimum 3.11 for ISO timestamps ending in Z). No network client, daemon or Meridian integration is installed. The SQLite database starts empty.

    python -B feeds/import_feeds.py
    python -B feeds/import_feeds.py --watch 30
    python -B -m unittest discover -s feeds -v

Watch mode checks a directory for complete UTF-8 JSON snapshots every 30 seconds until interrupted. Use --input for another directory or --db for another SQLite file. Another process must supply the files. Publish by atomic rename. Each changed file replaces its category transactionally. A valid empty set clears the category. A missing file leaves the previous data in place. Do not use incremental or partial exports. Imported data is untrusted and may be out of date.

| File under feeds/incoming | Accepted local format |
| --- | --- |
| orbital.json | Array of mean-element objects with NORAD_CAT_ID, EPOCH, MEAN_MOTION, ECCENTRICITY, INCLINATION, RA_OF_ASC_NODE, ARG_OF_PERICENTER and MEAN_ANOMALY. OBJECT_NAME optional. No position propagation. |
| weather.json | GeoJSON features with id, headline or event and sent, onset or effective. Ends or expires removes alerts from current counts. Also accepts events arrays with severeStorms category. |
| eruptions.json | Point features with id, title, time, event eruption and status active. Alternatively open volcanoes events with eruption-related titles. These are candidate reports only. Confirm activity with the source. |
| earthquakes.json | Point features with id, mag and time. Optional title, place and type. Default minimum magnitude 4.5, adjustable with --minimum. |

For GeoJSON use a FeatureCollection with fields in properties and id on the feature. Event arrays use an events wrapper, id, title, categories containing id objects, and geometry arrays with date fields. Numeric dates are Unix milliseconds. Naive ISO dates are assumed UTC. Report timestamps are source times, distinct from import time. Orbit epochs may be predictions. Counts alone never establish live coverage.

SQLite entries stores the original payload per category and ID. Sources tracks import times and change fingerprints. The console prints the newest 20 records per category. No network access has been used to verify external formats or coverage. Use only for development, never as an emergency alert system.

## Earthquake pilot, phase 1

Run the separate snapshot adapter from the portfolio root. The saved fixtures are synthetic USGS-shaped GeoJSON, including revisions, an explicit empty collection and malformed input. No provider capture was available locally.

    python -B feeds/usgs.py feeds/fixtures/revisions.geojson --output feeds/example/earthquakes.json
    python -B -m unittest discover -s feeds -v

Use a complete rolling collection, never incremental changes. The adapter validates the feature count and revision times. For each ID the latest update wins, with removal winning ties. Deleted, retracted, withdrawn, non-earthquake and null-magnitude records are excluded. The inclusive threshold defaults to 4.5 and can be set with --minimum. A valid zero count clears events. Output must be outside site/ and separate from the input. This envelope is independent of the raw input accepted by import_feeds.py.

### Snapshot contract

- schema is arok.earthquakes.v2 and source is USGS. sequence is metadata.generated in Unix milliseconds. generated_at is the same instant in UTC and expires_at is 30 minutes later. All date strings use ISO 8601 UTC with milliseconds. minimum_magnitude records the threshold.
- events is ordered by occurrence descending, then ID ascending. Each event has string id, numeric magnitude, optional USGS url, nullable string place, occurred_at, updated_at, longitude and latitude in degrees, and depth_km.
- sha256 is the lowercase hex digest of the envelope without sha256, encoded by usgs.encode using sorted keys, compact Python JSON, UTF-8 and no trailing newline. The file includes sha256 and a final LF. Verify against the original serialization, preserving floating point forms such as 35.0.
- The adapter flushes a temporary file beside the destination and replaces it atomically. With an existing snapshot it checks the digest and rejects sequence rollback. Missing or invalid input preserves the previous bytes and marks the separate .status.json sidecar stale. --require-fresh rejects expired data. Offline replay allows the dated example, marked stale. Only the snapshot would be published. Readers must honor expires_at even if the collector stops entirely.

## Vigil offline adapters

Run from the portfolio root. Each command uses a complete synthetic collection, never a delta. The five new adapters use an explicit UTC Unix millisecond collection time for reproducibility. The USGS collector uses provider metadata.generated as before. Do not use the synthetic time in a live workflow.

    python -B feeds/usgs.py feeds/fixtures/global.geojson --output meridian/data/earthquakes.json
    python -B feeds/firms.py feeds/fixtures/synthetic-firms.csv --generated 1797818400000 --output meridian/data/firms.json
    python -B feeds/nws.py feeds/fixtures/synthetic-nws.geojson --generated 1797818400000 --output meridian/data/nws.json
    python -B feeds/gdacs.py feeds/fixtures/synthetic-gdacs.xml --generated 1797818400000 --output meridian/data/gdacs.json
    python -B feeds/eonet.py feeds/fixtures/synthetic-eonet.json --generated 1797818400000 --output meridian/data/eonet.json
    python -B feeds/celestrak.py feeds/fixtures/synthetic-celestrak --generated 1797818400000 --output meridian/data/celestrak.json
    python -B -m unittest discover -s feeds -v

Build with node site/build.cjs and serve site/public on loopback. Preview data expires on the real clock. Browser tests set the clock near the fixture date. The release includes Vigil unless --without-vigil is passed, loads only same-origin /feeds/ snapshots and never ships fixtures or status sidecars. An absent snapshot displays as unavailable.

The common writer in snapshot.py handles the digest, atomic replacement, local stale sidecar and rollback checks. The earthquake v2 bytes are unchanged. Other files use arok.<layer>.v1 with source, sequence, generated_at, expires_at, events and sha256. Each record includes ID, title, category, occurred_at, updated_at, url, source_name and detail. Point coordinates are degrees. NWS may omit geometry. Orbital elements have no observed position. When a distinct update is unavailable the observation or element epoch is used. Snapshot TTLs are twice the proposed cadence except for the USGS 30 minutes. After twice the TTL the viewer greys out expired layers.

| File | Schedule | Inputs, aggregation and limits |
| --- | --- | --- |
| earthquakes.json | 10 min | USGS 4.5_day GeoJSON, local M4.5+ filter. 300000 bytes. |
| firms.json | 30 min | One VIIRS_NOAA20_NRT world request, one day. Count every CSV detection including coincident observations. Half-degree cells keep max FRP and latest time. 500000 bytes. When capped, publish largest cells first and preserve total_cells and total_detections. |
| nws.json | 5 min | US active GeoJSON only. Require NWS_USER_AGENT. One retry after five seconds. Remove expired and cancelled records, simplify boundaries at 0.01 degrees. If above 600000 bytes, omit polygon detail first, then keep newest alerts and disclose total_alerts. |
| gdacs.json | 10 min | rss_7d.xml. Latest episode per type and ID, green/orange/red. Credit Global Disaster Alert and Coordination System, GDACS, European Union (CC BY 4.0). 300000 bytes. |
| eonet.json | 60 min | Open v3 events only. Latest geometry, source links and categories. Overlap with other feeds is possible. 300000 bytes. |
| celestrak.json | 6 h | stations.json and visual.json OMM groups only. One request each, stop on any error, no retry. Use newest epoch per catalog ID. 300000 bytes. |

Over-cap collections without a reduction rule fail closed. Local status records failure while the last good data remains. A failed scheduled fetch stops before upload. Remote clients must use the last snapshot expiry because a clean runner has no persistent local sidecar or sequence. Before migration verify real provider shapes, volumes, publication timestamps, cross-run rollback protection, server ETags and a 60-second cache policy. Review SOURCES.md again. No secret belongs in fixtures or logs.

### Migration configuration, disabled

The draft feeds/.github-workflow-earthquakes.yml is outside the active workflow directory. Feed changes would run only offline tests. Each scheduled source has a separate gated job. GitHub may delay scheduled runs. Do not enable until migration review.

- Repository secrets FIRMS_MAP_KEY (Robert registers with NASA), AROK_FTPS_HOST, AROK_FTPS_USER, AROK_FTPS_PASSWORD. AROK_FTPS_HOST is the cPanel FTP endpoint; the workflow verifies the certificate as gator3265.hostgator.com (FTPS_TLS_NAME) and must keep doing so. Verify proposed FTPS names, trusted TLS host, dedicated feed-only home and atomic same-directory rename.
- Repository variable NWS_USER_AGENT must identify Vigil and a contact selected by Robert, e.g. (arok.ai Vigil, CONTACT). Missing or blank fails the NWS job. VIGIL_ENABLED must equal true to run scheduled collectors.
- Preview and release use satellite.js 7.2.0 under MIT. The vendored subset contains only the ES modules needed by json2satrec, propagate, gstime and eciToGeodetic. There is no bulk WASM or CDN. Positions and one-period tracks are SGP4 predictions. Elements older than seven days are hidden.

### Public workflow runbook

See PUBLIC-REPO.md. Actions are pinned to full commit SHAs (actions/checkout v7.0.1 3d3c42e5aac5ba805825da76410c181273ba90b1, actions/setup-python v7.1.0 6d4fd22b20465ccc0f7354476588e8df7c9ca0e0), verified by Claude on 2026-12-20 with git ls-remote; both run on node24. Keep the version comments when updating. Pull requests run offline tests only. On the default branch, select one collector per manual run even with VIGIL_ENABLED=false. Only schedules require VIGIL_ENABLED=true. Run earthquakes (USGS), nws, gdacs, eonet, firms, celestrak, close-approaches (CNEOS), kev, gdelt and finally dials, waiting for each to succeed before continuing.

Before any publishing run, Robert verifies that the FTPS login opens inside /feeds/ and manually places feeds/.htaccess and an empty .arok-feeds-root there once. Never place the marker in the web root. Every publishing job must retrieve that marker over explicit FTPS before writing any snapshot. A missing or unreadable marker stops the job. The workflow never writes server configuration. Scheduling skips fixture CI. Check source rate limits before a manual run, especially the CelesTrak cooldown.

Hosting guess to verify at migration: Apache or LiteSpeed honors the dedicated feed directory's .htaccess. Verify X-Robots-Tag noindex, nofollow on JSON responses. If unsupported, apply the same response header with a Cloudflare rule on /feeds/*.json. data-nosnippet suppresses snippets, not access.

GitHub emails before disabling public scheduled workflows after 60 days without repository activity. Re-enable from Actions or with gh workflow enable vigil.yml. Until then badges become stale or expired. Do not add automated activity.

### Meridian close approaches

    python -B feeds/cneos.py feeds/fixtures/synthetic-cneos --generated 1797818400000 --output meridian/data/close-approaches.json

The disabled job reads CAD (60 days within 20 LD) and Sentry once daily at 02:31 UTC. No key. The release loads /feeds/close-approaches.json with a synthetic fallback. Approach times remain JPL TDB. Recheck fields and terms at migration.

### Vigil OSINT

    python -B feeds/gdelt.py feeds/fixtures/synthetic-gdelt/lastupdate.txt --previous feeds/fixtures/synthetic-gdelt/previous --generated 1797818400000 --output scratch/gdelt
    python -B feeds/kev.py feeds/fixtures/synthetic-kev.json --generated 1797818400000 --output vigil/data/kev.json

The disabled GDELT job runs at minutes 02, 17, 32 and 47. It downloads only gdelt-state.json for replay, then lastupdate.txt. The --plan mode emits UTC slots after last_slot through the newest export, up to 96 quarters. Fetch all exports first. Export 404s become gaps and are retried on later advances. Unreadable exports are gaps. Retry timeouts once and fail the run after more than four timed-out slots. Other transport failures stop publication. Only the newest eight quarters are eligible for optional GKG downloads, newest first. Stop starting those downloads after 25 minutes of the fetch step, leaving time for counts and publication within the 45-minute job. Missing GKG leaves titles unavailable. A first run can omit --previous. Invalid state fails closed. The newest pair is checked against the listed lengths and MD5 checksums before extraction. Older ZIPs are checked during extraction. Local tab-separated fixtures use real byte counts and checksums. The reader also supports one-member ZIPs. Test HTTPS availability, archive name casing, column counts and size limits at migration. The documented GDELT URL uses HTTP. The draft deliberately requires HTTPS.

Conflict data and news credit The GDELT Project (https://www.gdeltproject.org/). Activity reflects reporting, with possible language bias, miscoding and duplicates. Dates use DATEADDED in UTC. The collector keeps up to 96 observed quarter-hours in gdelt-state.json with every region, one representative point where available and five distinct source domains per region. One report is one article for one place and one conflict group in one quarter-hour file. GDELT's NumSources covers only the first 15 minutes, so it is not used. Event IDs deduplicate only within a run. State sheds links to three then one per region before failing at 3000000 bytes and uploaded last. Retry from the previous cursor after interrupted display uploads. The 300000-byte conflict v3 display includes every region's [total, violence] pair but details for at most 150 regions. Its hourly trends use null below three observed quarters per hour. Reports include unplaced records, while Tension uses all coded records. GKG theme names were checked against live files on 2026-12-23. GDELT labels files about ten minutes ahead of the clock, so record times are capped at the collection time. The outlet directory is published before displays. Switches apply to whole host labels and regional links. GKG titles join by export slot and URL before topic filtering. News v2 retains up to 140 listed and 60 other items, ten per outlet, under 200000 bytes. Unlisted items are never shown. No article content is collected. Both snapshots record last_slot (latest slot considered), gap_slots and missing_slots for the trailing 96 quarters. Only export gaps affect counts. The first run collects a full day. A repeated slot does not reset freshness.

The CISA KEV catalog (https://www.cisa.gov/kev, CC0) runs at minute 23 every four hours. Download the previous snapshot for validation, then read the complete catalog. Count additions over 7 and 30 UTC calendar days including today. Cap the published rows at 100000 bytes, retaining full window counts. Check the CVE-filtered catalog links before enabling. Both jobs use the public workflow restrictions and the previously documented secrets. A missing or expired input has a written unavailable state. The synthetic preview starts at the fixture clock, while release uses the browser clock.

## M4 activity dials

Run from the project root with a new local output directory.

    python -B feeds/dials.py feeds/fixtures/dials --previous feeds/fixtures/dials/history.json --generated 1797818400000 --output scratch/dials

The disabled workflow template schedules dials at minute 41 of each hour on the default branch behind VIGIL_ENABLED. The workflow reads each prior with a run-specific query. On a history.json 404, both pulse.json and tension.json must also return 404. On a gdelt-state.json 404, both history.json and tension.json must return 404. Otherwise stop before uploads. Only manual recovery can set reset to the matching primary filename. The default is none. Scheduled and manual executions share a per-collector concurrency group. The local dials command uses files only. Keep the previous history safe.

Conflict v3 supplies full region_totals, including regions omitted from the display. Count all events and the conflict and violence subsets before map filters. Conflict share is in percentage points. A zero denominator excludes share. A partial rolling window can affect readings, especially after a cold start. Tension v2 movers compare violence for named published regions with at least 20 violence reports and 14 observations. The usual object carries world and regional report medians and observation counts from 14 observations onward. Rank up to five regions with positive unclipped robust scores, highest first, breaking ties by region ID.

Each UTC day freezes each Pulse input at its first same-UTC-day observation under yesterday's date. Daily inputs use their own generation time even after expiry. Live scores still require freshness. The first complete same-day GDELT observation freezes the conflict values and regions together. History v2 records conflict values and [all, violence] pairs only at 92 or more observed slots, zero filling only tracked regions. Keep 35 days, the top 300 regions by recent 30-day all-report totals and at most 400000 bytes. Reduce by 25 regions at a time to fit. Missing inputs stay missing. For each input take the latest 30 observations. Subtract their median from the current observation, divide by (1.4826 times the median absolute deviation plus one), and clip to [-3,3]. The index is 50 plus 50/3 times the mean of fresh scores. Expired snapshots are excluded. Require 30 observations per input and at least half fresh. Dial outputs expire in two hours.

Levels 5 through 1 start at 0, 35, 65, 80 and strictly above 92. Planet Pulse reflects hazard activity, including seasonal fires, aftershocks and US-only NWS alerts. Tension reflects reported conflict coverage, subject to language bias, duplicates, miscoding and location errors. Both are unofficial activity summaries.
