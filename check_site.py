"""Check the built site before it is committed and deployed.

build_site.sh runs this last. If any check fails it exits non-zero, the workflow stops before committing, and
GitHub Pages keeps serving the last good site. Every failure is listed, not just the first.

Checks that every data file parses, that all of them describe the same set of alerts, that the archive has not
shrunk since the last commit, and that every file a page loads exists.
"""
from __future__ import annotations

import csv
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).parent.absolute()
SITE = ROOT / "site"
problems: list[str] = []


def check(ok: bool, message: str) -> bool:
    if not ok:
        problems.append(message)
    return ok


def load_json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as e:
        problems.append(f"{path.relative_to(ROOT)} could not be read: {e}")
        return None


def committed_count() -> int | None:
    """Alerts in alerts.json as last committed, or None outside a git checkout."""
    try:
        text = subprocess.run(["git", "show", "HEAD:alerts.json"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout
        return len(json.loads(text))
    except (subprocess.CalledProcessError, FileNotFoundError, ValueError):
        return None


def main() -> None:
    alerts = load_json(ROOT / "alerts.json")
    if not check(isinstance(alerts, list) and len(alerts) > 0, "alerts.json is empty or not a list"):
        report()
    ids = [a.get("airshipId") for a in alerts]
    check(len(set(ids)) == len(ids), f"alerts.json has {len(ids) - len(set(ids))} duplicate airshipIds")
    before = committed_count()
    if before is not None:
        check(len(alerts) >= before, f"alerts.json shrank from {before} to {len(alerts)} alerts")

    with open(ROOT / "alerts.csv", newline="") as f:
        rows = sum(1 for _ in csv.DictReader(f))
    check(rows == len(alerts), f"alerts.csv has {rows} rows for {len(alerts)} alerts")

    try:
        items = ET.parse(SITE / "latest.rss").getroot().findall("./channel/item")
        check(len(items) > 0, "latest.rss has no items")
    except (OSError, ET.ParseError) as e:
        problems.append(f"latest.rss could not be parsed: {e}")

    copy = SITE / "alerts.json"
    check(copy.exists() and copy.stat().st_size == (ROOT / "alerts.json").stat().st_size,
          "site/alerts.json is missing or differs from alerts.json")

    # Everything the pages load must describe the same alerts as alerts-lite.json.
    lite = load_json(SITE / "alerts-lite.json")
    meta = load_json(SITE / "search-meta.json")
    if isinstance(lite, list) and meta:
        n = len(lite)
        check(n > 0.99 * len(alerts), f"alerts-lite.json has only {n} of {len(alerts)} alerts")
        check(meta.get("count") == n, f"search-meta.json counts {meta.get('count')} alerts, alerts-lite.json has {n}")
        size = (SITE / "embeddings.bin").stat().st_size if (SITE / "embeddings.bin").exists() else 0
        check(size == n * meta.get("dim", 0), f"embeddings.bin is {size} bytes, expected {n} x {meta.get('dim')}")
        for name in ("map.json", "timelines.json", "corrections.json"):
            data = load_json(SITE / name)
            if data is not None:
                check(data.get("n") == n, f"{name} was built for {data.get('n')} alerts, not {n}")
        m = load_json(SITE / "map.json")
        if m:
            check(len(m.get("x", [])) == len(m.get("y", [])) == n, "map.json coordinates do not match the alerts")

    # Every local file a page fetches, imports or links must exist.
    ref = re.compile(r"""(?:fetch\(\s*|from\s+|href=|src=)['"](\.?/?[\w./-]+\.(?:json|bin|js|css|html|rss))['"]""")
    for page in sorted(SITE.glob("*.html")):
        for target in set(ref.findall(page.read_text())):
            check((SITE / target.lstrip("./")).exists(), f"{page.name} refers to missing file {target}")

    report()


def report() -> None:
    if problems:
        print("Site check FAILED:", *problems, sep="\n  - ")
        sys.exit(1)
    print("Site check passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
