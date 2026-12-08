#!/usr/bin/env bash
# Rebuild every derived file from alerts.json: the CSV, the RSS feed, the site's alert list,
# the semantic search index, the story map and the story timelines.
set -euo pipefail
cd "$(dirname "$0")"
python make_csv.py
python make_rss.py
python make_search_index.py
python make_map.py
python make_timelines.py
python make_corrections.py
# The full archive is served from the site but not committed there (it is ignored by git),
# so the repository does not hold a second copy of it.
cp alerts.json site/alerts.json
python check_site.py  # stops here, before anything is committed or deployed, if the build looks wrong
