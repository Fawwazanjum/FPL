"""Step 2 (re-run of Step 1's selection): pick, for each predicted gameweek,
the latest report generated strictly before that gameweek's REAL deadline
(from the live FPL API, fetched read-only in step1b_deadlines.py), correctly
converting each report's naive local-time `generated_at` timestamp to UTC
(report timestamps are written in the machine's local time, which is
Europe/London / UK civil time including BST) before comparing against the
deadline (which the API returns already in UTC, trailing 'Z').

No existing model code or data is touched. Writes its own output file only.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPORTS_DIR = Path(__file__).resolve().parents[2] / "reports"
OUT_DIR = Path(__file__).resolve().parent

TARGET_GAMEWEEKS = [2, 4, 5, 6, 7, 8, 9, 10, 11, 12]


def _last_sunday(year: int, month: int) -> datetime:
    # last day of the month, then walk back to the preceding/same Sunday
    if month == 12:
        last_day = datetime(year, 12, 31)
    else:
        last_day = datetime(year, month + 1, 1) - timedelta(days=1)
    offset = (last_day.weekday() - 6) % 7  # weekday(): Mon=0..Sun=6
    return last_day - timedelta(days=offset)


def is_bst(naive_dt: datetime) -> bool:
    """UK civil time rule: BST (UTC+1) from 01:00 UTC on the last Sunday of
    March to 01:00 UTC on the last Sunday of October; GMT (UTC+0) otherwise.
    Verified against this machine's own tzname ('GMT Standard Time'/'GMT
    Summer Time') and current GMT offset (0) on 2026-12-03 — see conversation."""
    year = naive_dt.year
    bst_start = _last_sunday(year, 3).replace(hour=1, minute=0, second=0, microsecond=0)
    bst_end = _last_sunday(year, 10).replace(hour=1, minute=0, second=0, microsecond=0)
    return bst_start <= naive_dt < bst_end


def local_to_utc(naive_iso: str) -> datetime:
    naive = datetime.fromisoformat(naive_iso)
    offset_hours = 1 if is_bst(naive) else 0
    return (naive - timedelta(hours=offset_hours)).replace(tzinfo=timezone.utc)


def main() -> None:
    real_deadlines = json.loads(OUT_DIR.joinpath("step1b_real_deadlines.json").read_text(encoding="utf-8"))
    prior_selection = json.loads(OUT_DIR.joinpath("step1_report_inventory.json").read_text(encoding="utf-8"))

    # Group all reports by their upcoming_gameweek
    by_upcoming: dict[int, list[dict]] = {}
    for r in prior_selection:
        if "upcoming_gameweek" not in r or r.get("upcoming_gameweek") is None:
            continue
        by_upcoming.setdefault(r["upcoming_gameweek"], []).append(r)

    results = {}
    for gw in TARGET_GAMEWEEKS:
        deadline_str = real_deadlines.get(str(gw))
        if not deadline_str:
            print(f"GW{gw}: NO real deadline found in bootstrap-static — cannot select on real deadline")
            continue
        deadline_utc = datetime.fromisoformat(deadline_str.replace("Z", "+00:00"))

        candidates = by_upcoming.get(gw, [])
        valid = []
        for r in candidates:
            gen_utc = local_to_utc(r["generated_at"])
            if gen_utc < deadline_utc:
                valid.append((gen_utc, r))
        if not valid:
            print(f"GW{gw}: NO candidate report generated before real deadline {deadline_utc.isoformat()}!")
            results[gw] = None
            continue
        valid.sort(key=lambda t: t[0])
        chosen_gen_utc, chosen = valid[-1]
        results[gw] = {
            "file": chosen["file"],
            "generated_at_local": chosen["generated_at"],
            "generated_at_utc": chosen_gen_utc.isoformat(),
            "real_deadline_utc": deadline_utc.isoformat(),
            "margin_minutes": round((deadline_utc - chosen_gen_utc).total_seconds() / 60, 1),
        }
        print(
            f"GW{gw}: selected {chosen['file']}  "
            f"(generated {chosen_gen_utc.isoformat()} UTC, deadline {deadline_utc.isoformat()} UTC, "
            f"{results[gw]['margin_minutes']:.0f} min to spare)"
        )

    OUT_DIR.joinpath("step2_selected_reports.json").write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
