"""Step 1 (Prompt B): inspect what exists before computing anything. Read-only.
Reuses analysis/validation's deadline-based report selection (same 9 primary
gameweeks GW4-12, plus GW2 appendix) — does not recompute it.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS_DIR = ROOT / "reports"
DB_PATH = ROOT / "data" / "fpl_model.db"
VALIDATION_DIR = ROOT / "analysis" / "validation"
OUT_DIR = Path(__file__).resolve().parent
TEAM_ID = 1062551

PRIMARY_GAMEWEEKS = [4, 5, 6, 7, 8, 9, 10, 11, 12]
APPENDIX_GAMEWEEKS = [2]
ALL_GAMEWEEKS = APPENDIX_GAMEWEEKS + PRIMARY_GAMEWEEKS


def main() -> None:
    selected = json.loads(VALIDATION_DIR.joinpath("step2_selected_reports.json").read_text(encoding="utf-8"))
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    chips_rows = conn.execute("SELECT * FROM chips_used WHERE team_id=?", (TEAM_ID,)).fetchall()
    print("All chips ever used by this team:", [dict(r) for r in chips_rows])
    print()

    findings = {}
    for gw in ALL_GAMEWEEKS:
        info = selected.get(str(gw))
        entry = {"gameweek": gw}
        if info is None:
            entry["report"] = None
            print(f"GW{gw}: NO selected report (from Prompt A's selection) — cannot compare at all")
            findings[gw] = entry
            continue
        report_path = REPORTS_DIR / info["file"]
        report = json.loads(report_path.read_text(encoding="utf-8"))
        entry["report_file"] = info["file"]

        entry["has_current_lineup"] = report.get("current_lineup") is not None
        entry["has_recommended_lineup"] = report.get("recommended_lineup") is not None
        entry["has_transfer_recommendation"] = report.get("transfer_recommendation") is not None
        entry["current_lineup_based_on"] = (report.get("current_lineup") or {}).get("based_on")
        entry["recommended_lineup_based_on"] = (report.get("recommended_lineup") or {}).get("based_on")

        report_squad_ids = sorted(p["player_id"] for p in report["squad"]["players"])
        entry["report_squad_size"] = len(report_squad_ids)

        picks = conn.execute(
            "SELECT * FROM manager_picks WHERE team_id=? AND gameweek=? ORDER BY squad_position", (TEAM_ID, gw)
        ).fetchall()
        entry["has_manager_picks"] = len(picks) > 0
        entry["manager_picks_size"] = len(picks)
        actual_squad_ids = sorted(r["player_id"] for r in picks)

        entry["squad_matches_report"] = (report_squad_ids == actual_squad_ids)

        transfers = conn.execute(
            "SELECT * FROM manager_transfers WHERE team_id=? AND event=?", (TEAM_ID, gw)
        ).fetchall()
        entry["actual_transfers_this_event"] = [dict(r) for r in transfers]

        chips_this_gw = [dict(r) for r in chips_rows if r["event"] == gw]
        entry["chip_used_this_gw"] = chips_this_gw

        findings[gw] = entry
        print(
            f"GW{gw}: report={info['file']} | lineup/captain stored: cur={entry['has_current_lineup']} "
            f"rec={entry['has_recommended_lineup']} xferRec={entry['has_transfer_recommendation']} | "
            f"report_squad_size={entry['report_squad_size']} actual_picks_size={entry['manager_picks_size']} | "
            f"SQUAD MATCHES={entry['squad_matches_report']} | "
            f"actual_transfers_this_gw={len(entry['actual_transfers_this_event'])} | "
            f"chip_used={entry['chip_used_this_gw']}"
        )
        if not entry["squad_matches_report"]:
            print(f"   >>> MISMATCH: report's squad != actual picks for GW{gw} — "
                  f"report squad ids={report_squad_ids}")
            print(f"                 actual picks ids={actual_squad_ids}")

    OUT_DIR.joinpath("step1_findings.json").write_text(json.dumps(findings, indent=2), encoding="utf-8")
    conn.close()


if __name__ == "__main__":
    main()
