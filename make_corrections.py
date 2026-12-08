"""Find corrected alerts: alerts the Post sent to fix an earlier one, paired with the alert they fix.

A correction is recognised by its headline, which either starts with "Correction", "Corrects link" or
"Corrected link", or says what "an earlier alert" or "a previous alert" got wrong. The original is the
earlier alert, sent within two days before it, that is closest in meaning.

Reads site/alerts-lite.json and site/embeddings.bin; writes site/corrections.json, which carries both alerts
of each pair so the page needs nothing else.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

from make_timelines import days

THIS_DIR = Path(__file__).parent.absolute()
SITE_DIR = THIS_DIR / "site"
LITE_FILE = SITE_DIR / "alerts-lite.json"
VEC_FILE = SITE_DIR / "embeddings.bin"
META_FILE = SITE_DIR / "search-meta.json"
OUT_FILE = SITE_DIR / "corrections.json"

CORRECTION = re.compile(r"^(correction|correct(s|ed)( link)?)\b|\b(earlier|previous) (alert|version)\b", re.I)
PREFIX = re.compile(r"^\s*(correction|corrects link|corrected link|corrects)\s*:\s*", re.I)
# The note saying what was wrong always comes last: "... A previous alert said $7.2 trillion."
NOTE = re.compile(r"\s*\b(an?|the) (earlier|previous) (alert|version)\b.*$", re.I)
LINK = re.compile(r"\blink\b", re.I)
WINDOW_DAYS = 2
MIN_SIMILARITY = 0.75


def load():
    records = json.loads(LITE_FILE.read_text())
    meta = json.loads(META_FILE.read_text())
    vecs = np.fromfile(VEC_FILE, dtype=np.int8).reshape(-1, meta["dim"]).astype(np.float32) / meta["scale"]
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    return records, vecs


def label(headline: str) -> str:
    m = PREFIX.match(headline)
    return m.group(0) if m else ""


def split(headline: str) -> tuple[str, str]:
    """The corrected headline without its "Correction:" label, and the note saying what was wrong."""
    body = PREFIX.sub("", headline)
    m = NOTE.search(body)
    if not m or m.start() == 0:  # no note, or the whole headline is one
        return body, ""
    return body[:m.start()].strip(), m.group(0).strip()


def pick(r: dict) -> dict:
    return {k: r[k] for k in ("id", "h", "s", "k", "d", "u") if r.get(k)}


def main():
    records, vecs = load()
    t = np.array([days(r["d"]) for r in records])
    items = []
    for i, r in enumerate(records):
        if not CORRECTION.search(r["h"]):
            continue
        earlier = np.where((t < t[i]) & (t >= t[i] - WINDOW_DAYS))[0]
        if not len(earlier):
            continue
        sims = vecs[earlier] @ vecs[i]
        k = int(np.argmax(sims))
        if sims[k] < MIN_SIMILARITY:
            continue
        j = int(earlier[k])
        text, note = split(r["h"])
        items.append({
            "kind": "link" if LINK.search(label(r["h"]) + " " + note) else "fact",
            "fixed": text,
            "note": note,
            "minutes": round((t[i] - t[j]) * 1440),
            "original": pick(records[j]),
            "correction": pick(r),
            "_t": t[i],
        })
    items.sort(key=lambda x: -x.pop("_t"))
    OUT_FILE.write_text(json.dumps({"n": len(records), "items": items}, separators=(",", ":")))
    print(f"Wrote {OUT_FILE.name}: {len(items)} corrections")


if __name__ == "__main__":
    main()
