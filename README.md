# wapo-alerts
Data on washingtonpost.com alerts

The site in `site/` is a searchable archive of the alerts, published to GitHub Pages.

- `get_alerts.py` collects new alerts into `alerts.json`.
- `make_csv.py` and `make_rss.py` write `alerts.csv` and `site/latest.rss`.
- `make_search_index.py` writes `site/alerts-lite.json` (the compact list the page loads) and the semantic
  search index, `site/embeddings.bin` plus `site/search-meta.json`. It embeds each alert's headline and summary
  with [bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) (the quantized ONNX build at
  `Xenova/bge-small-en-v1.5`), and only embeds alerts that are not already in the index.

Semantic search runs entirely in the browser: the page loads the same model with
[transformers.js](https://huggingface.co/docs/transformers.js), embeds the query and ranks alerts by cosine
similarity. Each alert also has a "Similar alerts" link that uses the stored vectors directly.
