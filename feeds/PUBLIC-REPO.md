# Public collector allowlist

Keep this directory as feeds/ inside the public repository. Only copy the following paths relative to feeds/. For the workflow entry move the local draft .github-workflow-earthquakes.yml to the destination shown here at migration after replacing the action pins.

~~~
README.md
SOURCES.md
PUBLIC-REPO.md
.htaccess
../.github/workflows/vigil.yml
celestrak.py
dials.py
prior.py
test_prior.py
test_dials.py
fixtures/dials/conflict.json
fixtures/dials/earthquakes.json
fixtures/dials/eonet.json
fixtures/dials/firms.json
fixtures/dials/gdacs.json
fixtures/dials/history.json
fixtures/dials/nws.json
cneos.py
eonet.py
firms.py
gdacs.py
gdelt.py
export_download.py
outlets.json
fixtures/synthetic-gdelt/outlets.json
kev.py
nws.py
snapshot.py
streams.py
test_streams.py
test_cneos.py
test_layers.py
test_manifest.py
test_osint.py
test_usgs.py
usgs.py
fixtures/empty.geojson
fixtures/global.geojson
fixtures/malformed.geojson
fixtures/revisions.geojson
fixtures/synthetic-celestrak/stations.json
fixtures/synthetic-celestrak/visual.json
fixtures/synthetic-cneos/cad.json
fixtures/synthetic-cneos/malformed.json
fixtures/synthetic-cneos/sentry.json
fixtures/synthetic-eonet.json
fixtures/synthetic-firms.csv
fixtures/synthetic-gdacs.xml
fixtures/synthetic-gdelt/20261221013000.export.CSV
fixtures/synthetic-gdelt/20261221013000.gkg.csv
fixtures/synthetic-gdelt/20261221014500.export.CSV
fixtures/synthetic-gdelt/20261221014500.gkg.csv
fixtures/synthetic-gdelt/conflict.tsv
fixtures/synthetic-gdelt/lastupdate.txt
fixtures/synthetic-gdelt/news.tsv
fixtures/synthetic-gdelt/previous/gdelt-state.json
fixtures/synthetic-kev.json
fixtures/synthetic-nws.geojson
~~~

LICENSE placeholder for Robert to choose at migration. Exclude feeds.sqlite, incoming/, import_feeds.py, test_import.py, example/, local status files, caches, credentials and all other workspace content outside feeds/. Never publish the portfolio tree. Run the offline tests in the isolated public copy before enabling collection.
