#!/usr/bin/env bash
# Rebuild every derived file from alerts.json: the CSV, the RSS feed, the site's alert list,
# the semantic search index and the story map.
set -euo pipefail
cd "$(dirname "$0")"
python make_csv.py
python make_rss.py
python make_search_index.py
python make_map.py
cp alerts.json site/alerts.json
