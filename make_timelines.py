"""Find stories: runs of alerts that are close in meaning and sent within days of each other.

Two news alerts are linked when their embeddings are similar enough, with the bar rising the further apart
in time they were sent; a story is a connected group of linked alerts. Unlike the story map's clusters,
which gather a subject across years, these are single news events: a hurricane, a trial, a confirmation fight.

Reads site/alerts-lite.json and site/embeddings.bin; writes site/timelines.json, with alert rows in
alerts-lite.json order.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

from make_map import label_clusters

THIS_DIR = Path(__file__).parent.absolute()
SITE_DIR = THIS_DIR / "site"
LITE_FILE = SITE_DIR / "alerts-lite.json"
VEC_FILE = SITE_DIR / "embeddings.bin"
META_FILE = SITE_DIR / "search-meta.json"
OUT_FILE = SITE_DIR / "timelines.json"

BASE_SIMILARITY = 0.75   # cosine similarity needed to link two alerts sent at the same moment
PER_DAY = 0.02           # ...plus this much for each day between them
MAX_GAP_DAYS = 5         # alerts further apart than this are never linked directly
MIN_ALERTS = 3

# Recurring features cover many subjects in one alert, so they would chain unrelated stories together.
SKIP_TOPICS = {"news_quiz", "the7_briefs", "advice", "whats_new"}


def days(iso: str) -> float:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() / 86400


def find_stories(records, vecs):
    t = np.array([days(r["d"]) for r in records])
    order = [i for i in np.argsort(t) if records[i]["k"] not in SKIP_TOPICS]
    parent = {i: i for i in order}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for pos, i in enumerate(order):
        for j in order[pos + 1:]:
            gap = t[j] - t[i]
            if gap > MAX_GAP_DAYS:
                break
            if float(vecs[i] @ vecs[j]) >= BASE_SIMILARITY + PER_DAY * gap:
                parent[root(i)] = root(j)

    groups: dict[int, list[int]] = {}
    for i in order:
        groups.setdefault(root(i), []).append(i)
    return [sorted(g, key=lambda i: t[i]) for g in groups.values() if len(g) >= MIN_ALERTS], t


def describe(records, vecs, stories, t):
    labels = np.full(len(records), -1)
    for n, rows in enumerate(stories):
        labels[rows] = n
    keywords = label_clusters(records, labels)

    out = []
    for n, rows in enumerate(stories):
        sims = vecs[rows] @ vecs[rows].T
        central = rows[int(np.argmax(sims.mean(axis=1)))]  # the alert most like the rest
        times = t[rows]
        peak = max(int(np.searchsorted(times, x + 1, side="right") - k) for k, x in enumerate(times))
        out.append({
            "id": n,
            "title": records[central]["h"],
            "central": records[central]["id"],
            "keywords": keywords.get(n, ""),
            "rows": [int(i) for i in rows],
            "start": records[rows[0]]["d"],
            "end": records[rows[-1]]["d"],
            "days": round(float(times[-1] - times[0]), 2),
            "peak24": peak,
            "topics": dict(Counter(records[i]["k"] for i in rows).most_common()),
        })
    out.sort(key=lambda s: s["start"], reverse=True)
    for n, s in enumerate(out):
        s["id"] = n
    return out


def main() -> None:
    records = json.loads(LITE_FILE.read_text())
    meta = json.loads(META_FILE.read_text())
    vecs = np.fromfile(VEC_FILE, dtype=np.int8).astype(np.float32) / meta.get("scale", 127)
    vecs = vecs.reshape(len(records), meta["dim"])

    stories, t = find_stories(records, vecs)
    out = describe(records, vecs, stories, t)
    print(f"{len(out)} stories covering {sum(len(s['rows']) for s in out)} alerts")
    OUT_FILE.write_text(json.dumps({
        "n": len(records),
        "settings": {"base": BASE_SIMILARITY, "per_day": PER_DAY, "max_gap_days": MAX_GAP_DAYS, "min_alerts": MIN_ALERTS},
        "stories": out,
    }, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
