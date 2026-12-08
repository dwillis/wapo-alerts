"""Add alerts from another copy of alerts.json to this one, skipping ones already present.

Used by the update workflow when main moved while it ran: it resets to the latest main and merges
the alerts it fetched into that, so neither side's alerts are lost.

    python merge_alerts.py OTHER_ALERTS_JSON
"""
import json
import sys

LOCAL = "alerts.json"


def main(other_path: str) -> None:
    with open(LOCAL) as f:
        alerts = json.load(f)
    with open(other_path) as f:
        other = json.load(f)
    seen = {a["airshipId"] for a in alerts}
    added = [a for a in other if a["airshipId"] not in seen]
    with open(LOCAL, "w") as f:
        json.dump(alerts + added, f, indent=4)
    print(f"Merged {len(added)} alerts from {other_path}")


if __name__ == "__main__":
    main(sys.argv[1])
