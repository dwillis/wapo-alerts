# wapo-alerts
Data on washingtonpost.com alerts

The site in `site/` is a searchable archive of the alerts, published to GitHub Pages at
https://dwillis.github.io/wapo-alerts/.

- `get_alerts.py` collects new alerts into `alerts.json`.
- `make_csv.py` and `make_rss.py` write `alerts.csv` and `site/latest.rss`.
- `make_search_index.py` writes `site/alerts-lite.json` (the compact list the page loads) and the semantic
  search index, `site/embeddings.bin` plus `site/search-meta.json`. It embeds each alert's headline and summary
  with [bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) (the quantized ONNX build at
  `Xenova/bge-small-en-v1.5`), and only embeds alerts that are not already in the index.

- `make_map.py` writes `site/map.json`, the story map: a 2D layout of every alert by meaning
  ([UMAP](https://umap-learn.readthedocs.io/) on the embeddings) with clusters (HDBSCAN) labelled by their most
  distinctive words. Existing dots keep their positions from run to run (cached in `map_layout.json`); new alerts are
  placed among their nearest neighbours, and the whole layout is recomputed once 10% of alerts were placed that way.

- `make_timelines.py` writes `site/timelines.json`: stories found by linking news alerts that are similar in meaning
  and sent within days of each other (the similarity needed rises with the gap), then taking connected groups.

- `make_corrections.py` writes `site/corrections.json`: alerts that announce they correct an earlier one ("Correction:",
  "Corrected link:", "An earlier alert said…"), each paired with the alert it fixes, the closest in meaning sent in
  the two days before.

`build_site.sh` runs all of these after `get_alerts.py`. A single workflow, `update.yaml`, does the whole job every hour
(and on pushes to `main` or by hand): it collects alerts, using cookies from the `COOKIES_JSON` secret if that is set,
rebuilds the site, commits, and deploys to GitHub Pages. Runs queue rather than overlap; if `main` moves anyway, a run
rebuilds on top of it, merging in the alerts it fetched with `merge_alerts.py`. The full archive is published at
`alerts.json` on the site but committed only once, at the top of the repository.

Two checks guard the archive:

- `check_site.py` runs at the end of `build_site.sh`. It confirms that every data file parses, that they all describe
  the same alerts, that `alerts.json` has not shrunk since the last commit, and that every file a page loads exists.
  If anything fails, the run stops before committing, and GitHub Pages keeps serving the last good site.
- `check_collector.py` runs after each collection. `get_alerts.py` succeeds even when the API returns nothing new, so
  a broken collector looks like a quiet news day. When no alert has arrived for 30 hours (the longest quiet stretch
  outside known outages is under 23), the workflow opens an issue labelled `collector-stopped`, and closes it once
  alerts arrive again.

The site has six pages: search (`index.html`), the story map (`map.html`), story timelines (`timelines.html`),
time-of-day heatmaps (`when.html`), the editorial mix of topics by month (`mix.html`), and corrections
(`corrections.html`), where each corrected alert is shown against its original with the changed words marked. The last two are computed in the browser from
`alerts-lite.json`.

Semantic search runs entirely in the browser: the page loads the same model with
[transformers.js](https://huggingface.co/docs/transformers.js), embeds the query and ranks alerts by cosine
similarity. Each alert also has a "Similar alerts" link that uses the stored vectors directly.

## Running it yourself

The scripts are plain Python 3.12+ (any version the dependencies install on):

```sh
pip install -r requirements.txt
python -m playwright install --with-deps firefox   # get_alerts.py only uses Firefox
```

`python get_alerts.py` appends new alerts to `alerts.json`, with the help of a headless Firefox; without a
`cookies.json` (gitignored, next to the scripts — the `COOKIES_JSON` secret holds the same thing) the API may
return less than it does for a subscriber. Then `./build_site.sh` rebuilds every derived file from it.

The site's pages fetch their data, so `site/` needs a local server rather than the file system:
`python -m http.server --directory site` serves it at http://localhost:8000.
