"""Step 1b: fetch real gameweek deadlines from the live FPL API, read-only.
Does NOT write to the database, does NOT use the model's cache layer, does NOT
import/modify any existing model code.
"""
from __future__ import annotations

import json
from pathlib import Path

import requests

OUT_DIR = Path(__file__).resolve().parent


def main() -> None:
    resp = requests.get("https://fantasy.premierleague.com/api/bootstrap-static/", timeout=30)
    resp.raise_for_status()
    data = resp.json()
    events = data.get("events", [])
    deadlines = {}
    for ev in events:
        gw = ev.get("id")
        dt = ev.get("deadline_time")
        deadlines[gw] = dt
        print(f"GW{gw}: deadline_time = {dt}")
    OUT_DIR.joinpath("step1b_real_deadlines.json").write_text(json.dumps(deadlines, indent=2), encoding="utf-8")
    print(f"\nFetched {len(deadlines)} events. Saved to step1b_real_deadlines.json")


if __name__ == "__main__":
    main()
