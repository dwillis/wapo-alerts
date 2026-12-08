"""Report whether the collector is still bringing in alerts.

get_alerts.py exits cleanly even when the API hands back nothing new (an empty list, a stale list, a blocked
request turned into an empty page), so a broken collector looks like a quiet news day. In April 2026 that went
on for 13 days. This compares the newest alert in alerts.json with the current time; the workflow opens an issue
when the gap passes STALE_HOURS and closes it once alerts arrive again.

Between real outages, the longest quiet stretch in the archive is under 23 hours.

Prints a one-line status. Under GitHub Actions, also writes stale, hours and newest to $GITHUB_OUTPUT.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

ALERTS_FILE = Path(__file__).parent / "alerts.json"
STALE_HOURS = 30


def sent_at(alert: dict) -> datetime | None:
    custom = (((alert.get("notification") or {}).get("ios") or {}).get("extra") or {}).get("custom") or {}
    dt = custom.get("datetime")
    return datetime.fromisoformat(dt.replace("Z", "+00:00")) if dt else None


def main() -> None:
    times = [t for t in map(sent_at, json.loads(ALERTS_FILE.read_text())) if t]
    newest = max(times)
    hours = (datetime.now(timezone.utc) - newest).total_seconds() / 3600
    stale = hours > STALE_HOURS
    print(f"Newest alert: {newest.isoformat()} ({hours:.1f} hours ago). "
          + (f"STALE: over {STALE_HOURS} hours with no new alerts." if stale else "Collector OK."))
    if out := os.environ.get("GITHUB_OUTPUT"):
        with open(out, "a") as f:
            f.write(f"stale={'true' if stale else 'false'}\nhours={hours:.0f}\nnewest={newest.isoformat()}\n")


if __name__ == "__main__":
    main()
