"""Step 3 extension: gather RAW evidence for classifying each lineup/captain/
transfer divergence as news-driven, judgement, or unclear. Read-only -
prints/saves evidence only; classification itself is done by hand afterward
(in REPORT_DIVERGENCE_CLASSIFICATION.md) quoting this evidence directly,
rather than regex-guessing dates out of free text.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS_DIR = ROOT / "reports"
NEWS_OVERRIDES_PATH = ROOT / "news_overrides.yaml"
VALIDATION_DIR = ROOT / "analysis" / "validation"
OUT_DIR = Path(__file__).resolve().parent


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def reports_for_upcoming_gw(inventory: list[dict], upcoming_gw: int) -> list[dict]:
    # Excludes broken/empty bootstrap runs (n_xpts_players == 0) - comparing
    # against one of those as "the earliest state" would just show "nothing
    # was computed yet", not "no news was known yet", which is a different
    # claim this script must not make.
    rows = [r for r in inventory if r.get("upcoming_gameweek") == upcoming_gw and r.get("n_xpts_players", 0) > 0]
    rows.sort(key=lambda r: r["generated_at"])
    return rows


def player_evidence_in_report(report: dict, player_id: int) -> dict:
    out = {}
    for p in report["squad"]["players"]:
        if p["player_id"] == player_id:
            out["owned_status"] = p.get("status")
            out["owned_news"] = p.get("news")
            break
    analysis = report.get("analysis") or {}
    xp = (analysis.get("xpts_by_player") or {}).get(str(player_id))
    if xp:
        out["reasoning"] = xp.get("reasoning")
        out["confidence"] = xp.get("confidence")
        out["p_full_involvement"] = xp.get("p_full_involvement")
    nov = report.get("news_overrides_applied") or []
    for n in nov:
        if n["player_id"] == player_id:
            out["news_override_applied"] = {
                "status": n.get("status"),
                "chance_of_playing_override": n.get("chance_of_playing_override"),
                "role_note": n.get("role_note"),
                "role_direction": n.get("role_direction"),
                "set_piece_note": n.get("set_piece_note"),
                "note": n.get("note"),
                "source": n.get("source"),
            }
    return out


def earliest_vs_selected(inventory: list[dict], selected_file: str, upcoming_gw: int, player_ids: list[int]) -> dict:
    all_reports = reports_for_upcoming_gw(inventory, upcoming_gw)
    if not all_reports:
        return {"error": "no reports found"}
    earliest_file = all_reports[0]["file"]
    earliest = load_json(REPORTS_DIR / earliest_file)
    selected = load_json(REPORTS_DIR / selected_file)
    result = {
        "n_reports_this_gw": len(all_reports),
        "earliest_file": earliest_file,
        "earliest_generated_at": all_reports[0]["generated_at"],
        "selected_file": selected_file,
        "selected_generated_at": next(r["generated_at"] for r in all_reports if r["file"] == selected_file),
        "players": {},
    }
    for pid in player_ids:
        result["players"][pid] = {
            "earliest": player_evidence_in_report(earliest, pid),
            "selected": player_evidence_in_report(selected, pid),
        }
    return result


def current_news_overrides_text_for_player(pid: int) -> str | None:
    raw = NEWS_OVERRIDES_PATH.read_text(encoding="utf-8") if NEWS_OVERRIDES_PATH.exists() else ""
    lines = raw.splitlines()
    marker = f"  {pid}:"
    for i, line in enumerate(lines):
        if line.startswith(marker):
            block = [line]
            for j in range(i + 1, len(lines)):
                if lines[j].startswith("  ") and not lines[j].startswith("   ") and lines[j].strip().endswith(":") and ":" in lines[j][:6]:
                    break
                if lines[j].startswith("  ") and lines[j][2].isdigit():
                    break
                block.append(lines[j])
            return "\n".join(block)
    return None


def main() -> None:
    inventory = load_json(VALIDATION_DIR / "step1_report_inventory.json")
    selected_reports = load_json(VALIDATION_DIR / "step2_selected_reports.json")
    lineup_results = load_json(OUT_DIR / "lineup_results.json")
    transfer_results = load_json(OUT_DIR / "transfer_results.json")

    events = {}  # gw -> list of {"type", "players": [...]}

    for gw_str, r in lineup_results.items():
        gw = int(gw_str)
        if "error" in r:
            continue
        ev_list = []
        xi_players = [p["player_id"] for p in r["players_model_started_i_benched"]] + \
                     [p["player_id"] for p in r["players_i_started_model_benched"]]
        if xi_players:
            ev_list.append({"type": "lineup_xi", "players": xi_players})
        if r.get("captain_differs"):
            cap_players = [p for p in [r.get("model_captain"), r.get("actual_captain")] if p]
            ev_list.append({"type": "captain", "players": cap_players})
        if ev_list:
            events.setdefault(gw, []).extend(ev_list)

    for gw_str, r in transfer_results.items():
        gw = int(gw_str)
        if r.get("excluded") or r.get("followed_recommendation") or r.get("no_move_either_side") or "error" in r:
            continue
        players = list(set((r.get("model_transfer_in") or []) + (r.get("model_transfer_out") or []) +
                            (r.get("actual_transfer_in") or []) + (r.get("actual_transfer_out") or [])))
        events.setdefault(gw, []).append({"type": "transfer", "players": players})

    evidence = {}
    for gw, ev_list in events.items():
        info = selected_reports.get(str(gw))
        if info is None:
            continue
        all_players = sorted(set(p for ev in ev_list for p in ev["players"]))
        evidence[gw] = {
            "selected_report": info["file"],
            "margin_minutes_report_to_deadline": info["margin_minutes"],
            "real_deadline_utc": info["real_deadline_utc"],
            "events": ev_list,
            "report_history": earliest_vs_selected(inventory, info["file"], gw, all_players),
            "current_news_overrides_yaml_text": {pid: current_news_overrides_text_for_player(pid) for pid in all_players},
        }

    OUT_DIR.joinpath("step3_evidence.json").write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote evidence for {len(evidence)} gameweeks to step3_evidence.json")
    for gw, e in sorted(evidence.items()):
        print(f"\nGW{gw}: {len(e['report_history']['players'])} players checked, "
              f"{e['report_history']['n_reports_this_gw']} report(s) exist for this gw "
              f"(earliest {e['report_history']['earliest_generated_at']} -> selected {e['report_history']['selected_generated_at']}), "
              f"margin={e['margin_minutes_report_to_deadline']}min")


if __name__ == "__main__":
    main()
