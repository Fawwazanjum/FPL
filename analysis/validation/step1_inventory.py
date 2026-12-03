"""Step 1: inventory every saved report, with NO modification of existing
model code/config/db. Read-only inspection script.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

REPORTS_DIR = Path(__file__).resolve().parents[2] / "reports"
DB_PATH = Path(__file__).resolve().parents[2] / "data" / "fpl_model.db"
OUT_DIR = Path(__file__).resolve().parent


def main() -> None:
    rows = []
    for path in sorted(REPORTS_DIR.glob("report_gw*_*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            rows.append({"file": path.name, "error": str(exc)})
            continue
        meta = data.get("metadata", {})
        analysis = data.get("analysis") or {}
        xpts_by_player = analysis.get("xpts_by_player") or {}
        sample_fields = sorted(next(iter(xpts_by_player.values())).keys()) if xpts_by_player else []
        rows.append({
            "file": path.name,
            "gameweek": meta.get("gameweek"),
            "upcoming_gameweek": meta.get("upcoming_gameweek"),
            "generated_at": meta.get("generated_at"),
            "n_xpts_players": len(xpts_by_player),
            "sample_fields": sample_fields,
        })

    OUT_DIR.joinpath("step1_report_inventory.json").write_text(
        json.dumps(rows, indent=2), encoding="utf-8"
    )
    for r in rows:
        print(r.get("file"), "| gw=", r.get("gameweek"), "| upcoming=", r.get("upcoming_gameweek"),
              "| generated_at=", r.get("generated_at"), "| n_players=", r.get("n_xpts_players"))

    # Total player pool size, for comparison against n_xpts_players (scoped vs full pool)
    conn = sqlite3.connect(DB_PATH)
    total_players = conn.execute("SELECT COUNT(DISTINCT player_id) FROM player_snapshots").fetchone()[0]
    print("\nTotal distinct players ever seen in player_snapshots:", total_players)

    # First kickoff per gameweek (deadline proxy)
    print("\nFirst kickoff time per gameweek (deadline proxy):")
    cur = conn.execute(
        "SELECT gameweek, MIN(kickoff_time) FROM fixtures WHERE kickoff_time IS NOT NULL GROUP BY gameweek ORDER BY gameweek"
    )
    kickoffs = {}
    for gw, kt in cur.fetchall():
        kickoffs[gw] = kt
        print(f"  GW{gw}: {kt}")
    OUT_DIR.joinpath("step1_first_kickoffs.json").write_text(json.dumps(kickoffs, indent=2), encoding="utf-8")
    conn.close()


if __name__ == "__main__":
    main()
