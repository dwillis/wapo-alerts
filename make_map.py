"""Build the story map: a 2D layout of every alert by meaning, with labelled story clusters.

Reads site/alerts-lite.json and site/embeddings.bin (written by make_search_index.py) and writes:
  site/map.json     coordinates and cluster ids in alerts-lite.json row order, plus cluster labels
  map_layout.json   id -> [x, y] cache. Later runs keep these positions and place only new alerts,
                    among their nearest neighbours, so the map stays put; the whole layout is
                    recomputed once enough alerts have been placed that way.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import numpy as np

THIS_DIR = Path(__file__).parent.absolute()
SITE_DIR = THIS_DIR / "site"
LITE_FILE = SITE_DIR / "alerts-lite.json"
VEC_FILE = SITE_DIR / "embeddings.bin"
META_FILE = SITE_DIR / "search-meta.json"
MAP_FILE = SITE_DIR / "map.json"
LAYOUT_CACHE = THIS_DIR / "map_layout.json"

GRID = 10000  # coordinates are stored as integers in [0, GRID]
MIN_CLUSTER = 12
NEIGHBOURS = 10        # new alerts are placed among this many nearest old ones
RELAYOUT_SHARE = 0.10  # redo the whole layout once this share of alerts was placed that way

# Words that appear across all kinds of alerts and say nothing about the story.
EXTRA_STOPWORDS = {
    "follow", "live", "coverage", "updates", "update", "says", "said", "say", "new", "latest",
    "washington", "post", "read", "today", "week", "year", "years", "day", "days", "just",
    "according", "people", "time", "like", "make", "way", "want", "need", "know", "think",
    "things", "thing", "good", "best", "really", "lot", "did", "does", "don", "isn", "ve",
    "ll", "re", "got", "getting", "takes", "take", "come", "comes", "going", "look", "looks",
    "help", "tell", "told", "here", "s", "t", "quiz", "news",
    # template words from recurring features (news quiz, The 7)
    "record", "answer", "earn", "points", "beat", "average", "try", "finish", "play", "catch",
    "minutes", "stories", "score", "streak", "guess", "headlines",
    "jr", "vs", "mr", "ms", "dr", "st", "sen", "rep", "gov",
}

# Recurring features whose clusters are named after the feature. Quiz and briefing clusters
# mix many unrelated subjects, so their distinctive words are noise; advice columns keep theirs.
FEATURE_NAMES = {"news_quiz": ("News quiz", False), "the7_briefs": ("The 7 briefing", False), "advice": ("Advice", True)}


def load_inputs():
    records = json.loads(LITE_FILE.read_text())
    meta = json.loads(META_FILE.read_text())
    vecs = np.fromfile(VEC_FILE, dtype=np.int8).astype(np.float32) / meta.get("scale", 127)
    vecs = vecs.reshape(len(records), meta["dim"])
    return records, vecs


def load_cache() -> dict:
    try:
        cache = json.loads(LAYOUT_CACHE.read_text())
        return cache if "coords" in cache else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def full_layout(vecs):
    import umap

    reducer = umap.UMAP(n_neighbors=15, min_dist=0.08, metric="cosine", random_state=42)
    return reducer.fit_transform(vecs).astype(np.float64)


def place_new(records, vecs, cache):
    """Keep known alerts where they were; put each new one among its nearest neighbours."""
    coords = np.zeros((len(records), 2))
    known = np.array([r["id"] in cache["coords"] for r in records])
    for i in np.where(known)[0]:
        coords[i] = cache["coords"][records[i]["id"]]
    new, old = np.where(~known)[0], np.where(known)[0]
    if len(new):
        sims = vecs[new] @ vecs[old].T
        k = min(NEIGHBOURS, len(old))
        top = np.argpartition(-sims, k - 1, axis=1)[:, :k]
        for row, i in enumerate(new):
            w = np.maximum(sims[row, top[row]], 1e-3) ** 4  # lean hard on the closest matches
            coords[i] = (coords[old[top[row]]] * w[:, None]).sum(axis=0) / w.sum()
    return coords, len(new)


def cluster(coords):
    from sklearn.cluster import HDBSCAN

    return HDBSCAN(min_cluster_size=MIN_CLUSTER, min_samples=6).fit_predict(coords)


def label_clusters(records, labels):
    """Name each cluster by its most distinctive words (class-based TF-IDF over headlines)."""
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, CountVectorizer

    ids = sorted(set(labels) - {-1})
    docs = [" ".join(f"{records[i]['h']} {records[i]['s']}" for i in np.where(labels == c)[0]) for c in ids]
    vectorizer = CountVectorizer(
        stop_words=list(ENGLISH_STOP_WORDS | EXTRA_STOPWORDS),
        ngram_range=(1, 2),
        min_df=2,
        token_pattern=r"(?u)\b[A-Za-z][A-Za-z’'.-]+\b",
        preprocessor=lambda s: re.sub(r"[’']s\b", "", s.lower()),
    )
    counts = vectorizer.fit_transform(docs).astype(np.float64)
    terms = np.array(vectorizer.get_feature_names_out())
    tf = counts.multiply(1 / np.maximum(counts.sum(axis=1), 1)).tocsr()
    freq = np.asarray(counts.sum(axis=0)).ravel()
    idf = np.log(1 + counts.sum() / len(ids) / np.maximum(freq, 1))
    scores = tf.multiply(idf).tocsr()

    # Show each word in its most common capitalisation ("harris" -> "Harris", "ai" -> "AI").
    surface: dict[str, Counter] = {}
    for r in records:
        for tok in re.findall(r"[A-Za-z][A-Za-z.-]+", f"{r['h']} {r['s']}"):
            surface.setdefault(tok.lower(), Counter())[tok] += 1
    display = {w: c.most_common(1)[0][0] for w, c in surface.items()}

    out = {}
    for n, c in enumerate(ids):
        rows = np.where(labels == c)[0]
        row = scores.getrow(n).toarray().ravel()
        words = []
        used: set[str] = set()
        for t in terms[np.argsort(-row)[:40]]:
            parts = set(t.split())
            # Skip repeats and near-repeats: "vaccine"/"vaccines", "Israel"/"Israeli".
            if parts & used or any(a[:5] == b[:5] and min(len(a), len(b)) >= 5 for a in parts for b in used):
                continue
            used |= parts
            words.append(" ".join(display.get(w, w) for w in t.split()))
            if len(words) == 3:
                break
        topic, topic_n = Counter(records[i]["k"] for i in rows).most_common(1)[0]
        label = " · ".join(words)
        if topic in FEATURE_NAMES and topic_n >= 0.7 * len(rows):
            name, keep_words = FEATURE_NAMES[topic]
            label = f"{name}: {label}" if keep_words else name
        out[int(c)] = label
    return out


def merge_and_describe(records, labels, names):
    """Merge clusters that got the same name (e.g. several quiz clusters) and describe each."""
    first_id = {}
    for c in sorted(names):
        first_id.setdefault(names[c], c)
    labels = np.array([first_id[names[c]] if c != -1 else -1 for c in labels])
    clusters = []
    for c in sorted(set(labels) - {-1}):
        rows = np.where(labels == c)[0]
        dates = sorted(records[i]["d"] for i in rows)
        clusters.append({
            "id": int(c),
            "label": names[c],
            "n": int(len(rows)),
            "first": dates[0][:10],
            "last": dates[-1][:10],
            "topic": Counter(records[i]["k"] for i in rows).most_common(1)[0][0],
        })
    return labels, clusters


def main() -> None:
    records, vecs = load_inputs()
    cache = load_cache()
    known = sum(r["id"] in cache.get("coords", {}) for r in records)
    since_full = len(records) - cache.get("full_n", 0)

    if not cache or known < 0.9 * len(records) or since_full > RELAYOUT_SHARE * len(records):
        print(f"{len(records)} alerts; computing a fresh layout")
        coords = full_layout(vecs)
        full_n = len(records)
    else:
        coords, n_new = place_new(records, vecs, cache)
        full_n = cache["full_n"]
        if n_new == 0 and len(cache["coords"]) == len(records) and MAP_FILE.exists():
            print("No new alerts; keeping the existing map")
            return
        print(f"{len(records)} alerts; placed {n_new} new alerts on the existing layout")

    labels = cluster(coords)
    labels, clusters = merge_and_describe(records, labels, label_clusters(records, labels))
    print(f"{len(clusters)} clusters; {int((labels == -1).sum())} unclustered alerts")

    lo, hi = coords.min(axis=0), coords.max(axis=0)
    scaled = np.round((coords - lo) / (hi - lo).max() * GRID).astype(int)
    for c in clusters:  # put each label at the middle of its cluster (its largest part, if merged)
        pts = scaled[labels == c["id"]]
        dense = pts[np.linalg.norm(pts - np.median(pts, axis=0), axis=1) <= np.percentile(
            np.linalg.norm(pts - np.median(pts, axis=0), axis=1), 50)]
        c["x"], c["y"] = (int(v) for v in np.median(dense, axis=0))

    MAP_FILE.write_text(json.dumps({
        "grid": GRID,
        "n": len(records),
        "x": scaled[:, 0].tolist(),
        "y": scaled[:, 1].tolist(),
        "c": labels.astype(int).tolist(),
        "clusters": clusters,
    }, separators=(",", ":")))
    LAYOUT_CACHE.write_text(json.dumps({
        "full_n": full_n,
        "coords": {r["id"]: [round(float(x), 4), round(float(y), 4)] for r, (x, y) in zip(records, coords)},
    }, separators=(",", ":")))


if __name__ == "__main__":
    main()
