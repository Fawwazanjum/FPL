"""Prompt B, Steps 2-5: lineup, captaincy and transfer comparison between the
raw model's recommendation and the actual decision that went through the
human/LLM review step. Read-only: imports ONE existing pure function
(lineup_optimizer.solve, no DB/file I/O inside it) to recompute the model's
lineup choice on the player set actually owned that week, wherever that set
differs from the report's own stored squad (see step1_inspect.py findings -
this happens most weeks because a transfer was made between report
generation and the deadline). No existing file is modified; all output is
written under analysis/overrides/.
"""
from __future__ import annotations

import json
import math
import random
import statistics
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from fpl_model.optimizer import lineup_optimizer  # noqa: E402  (existing, unmodified, pure function)

REPORTS_DIR = ROOT / "reports"
DB_PATH = ROOT / "data" / "fpl_model.db"
VALIDATION_DIR = ROOT / "analysis" / "validation"
OUT_DIR = Path(__file__).resolve().parent
TEAM_ID = 1062551

PRIMARY_GAMEWEEKS = [4, 5, 6, 7, 8, 9, 10, 11, 12]
APPENDIX_GAMEWEEKS = [2]
ALL_GAMEWEEKS = APPENDIX_GAMEWEEKS + PRIMARY_GAMEWEEKS
WILDCARD_GAMEWEEKS = {4}  # chips_used: wildcard @ event=4 -- excluded from the transfer (Step 4) table
MAX_REAL_GW_WITH_RESULTS = 12  # player_gw_history has 0 rows for GW13 at analysis time
RNG_SEED = 20261203
N_BOOTSTRAP = 10000


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def actual_points_map(conn: sqlite3.Connection, gw: int) -> dict[int, int]:
    rows = conn.execute("SELECT player_id, total_points FROM player_gw_history WHERE gameweek=?", (gw,)).fetchall()
    return {r["player_id"]: r["total_points"] or 0 for r in rows}


def actual_picks(conn: sqlite3.Connection, gw: int) -> dict:
    rows = conn.execute(
        "SELECT * FROM manager_picks WHERE team_id=? AND gameweek=? ORDER BY squad_position", (TEAM_ID, gw)
    ).fetchall()
    squad = [r["player_id"] for r in rows]
    starting_xi = [r["player_id"] for r in rows if r["squad_position"] <= 11]
    captain = next((r["player_id"] for r in rows if r["is_captain"]), None)
    vice = next((r["player_id"] for r in rows if r["is_vice_captain"]), None)
    return {"squad": squad, "starting_xi": starting_xi, "captain": captain, "vice_captain": vice}


def score_lineup(starting_xi: list[int], captain: int | None, actual_pts: dict[int, int]) -> int:
    total = sum(actual_pts.get(p, 0) for p in starting_xi)
    if captain is not None:
        total += actual_pts.get(captain, 0)  # double by adding the captain's score a second time
    return total


def load_report(file: str) -> dict:
    return json.loads((REPORTS_DIR / file).read_text(encoding="utf-8"))


def xpts_and_positions(report: dict) -> tuple[dict[int, float], dict[int, str]]:
    xp = report["analysis"]["xpts_by_player"]
    xpts_next_gw = {int(pid): v["xpts_next_gw"] for pid, v in xp.items()}
    positions = {int(pid): v["position"] for pid, v in xp.items()}
    return xpts_next_gw, positions


def step2_3_lineup_and_captaincy(conn, gw: int, report: dict) -> dict:
    xpts_next_gw, positions = xpts_and_positions(report)
    picks = actual_picks(conn, gw)
    actual_pts = actual_points_map(conn, gw)

    missing = [p for p in picks["squad"] if p not in xpts_next_gw]
    if missing:
        return {"gameweek": gw, "error": f"players missing from report's xpts pool: {missing}"}

    model_plan = lineup_optimizer.solve(picks["squad"], positions, xpts_next_gw)

    model_score = score_lineup(model_plan.starting_xi, model_plan.captain, actual_pts)
    actual_score = score_lineup(picks["starting_xi"], picks["captain"], actual_pts)

    xi_diff_out = sorted(set(model_plan.starting_xi) - set(picks["starting_xi"]))  # model started, I benched
    xi_diff_in = sorted(set(picks["starting_xi"]) - set(model_plan.starting_xi))    # I started, model benched

    def name_pts(pid):
        return {"player_id": pid, "actual_points": actual_pts.get(pid, 0)}

    # Step 3: captaincy, plus "highest-owned player as captain" baseline
    squad_rows = conn.execute(
        "SELECT player_id, selected_by_percent FROM player_snapshots WHERE gameweek=? AND player_id IN (%s)"
        % ",".join("?" * len(picks["squad"])),
        (gw, *picks["squad"]),
    ).fetchall()
    ownership = {r["player_id"]: (r["selected_by_percent"] or 0.0) for r in squad_rows}
    highest_owned = max(picks["squad"], key=lambda p: ownership.get(p, 0.0)) if picks["squad"] else None

    return {
        "gameweek": gw,
        "model_starting_xi": model_plan.starting_xi,
        "model_captain": model_plan.captain,
        "actual_starting_xi": picks["starting_xi"],
        "actual_captain": picks["captain"],
        "model_lineup_points": model_score,
        "actual_lineup_points": actual_score,
        "lineup_diff_actual_minus_model": actual_score - model_score,
        "players_model_started_i_benched": [name_pts(p) for p in xi_diff_out],
        "players_i_started_model_benched": [name_pts(p) for p in xi_diff_in],
        "captain_differs": model_plan.captain != picks["captain"],
        "model_captain_points_doubled": 2 * actual_pts.get(model_plan.captain, 0) if model_plan.captain else None,
        "actual_captain_points_doubled": 2 * actual_pts.get(picks["captain"], 0) if picks["captain"] else None,
        "captaincy_diff_actual_minus_model": (
            2 * actual_pts.get(picks["captain"], 0) - 2 * actual_pts.get(model_plan.captain, 0)
            if picks["captain"] and model_plan.captain else None
        ),
        "highest_owned_player": highest_owned,
        "highest_owned_ownership_pct": ownership.get(highest_owned) if highest_owned else None,
        "highest_owned_captain_points_doubled": 2 * actual_pts.get(highest_owned, 0) if highest_owned else None,
    }


def step4_transfers(conn, gw: int, report: dict) -> dict:
    if gw in WILDCARD_GAMEWEEKS:
        return {"gameweek": gw, "excluded": True, "reason": "wildcard chip used this gameweek (full squad rebuild, not a like-for-like single transfer)"}

    rec = report.get("transfer_recommendation")
    if rec is None:
        return {"gameweek": gw, "error": "no transfer_recommendation stored"}

    model_option = rec["hit_option"] if rec["recommended"] == "hit" else rec["banked_option"]
    model_in = [m["player_id"] for m in model_option["transfers_in"]]
    model_out = [m["player_id"] for m in model_option["transfers_out"]]
    model_hit_cost = model_option["hit_cost_applied"] if rec["recommended"] == "hit" else 0

    actual_rows = conn.execute(
        "SELECT element_in, element_out FROM manager_transfers WHERE team_id=? AND event=?", (TEAM_ID, gw)
    ).fetchall()
    actual_in = [r["element_in"] for r in actual_rows]
    actual_out = [r["element_out"] for r in actual_rows]
    actual_hit_cost = conn.execute(
        "SELECT event_transfers_cost FROM manager_history WHERE team_id=? AND gameweek=?", (TEAM_ID, gw)
    ).fetchone()
    actual_hit_cost = actual_hit_cost["event_transfers_cost"] if actual_hit_cost else 0

    followed_recommendation = (sorted(model_in) == sorted(actual_in)) and (sorted(model_out) == sorted(actual_out))

    if not model_in and not actual_in:
        return {"gameweek": gw, "no_move_either_side": True, "model_recommended": rec["recommended"]}

    # Horizon windows: how many REAL gameweeks of results actually exist after `gw`
    avail_1 = 1 if gw + 1 <= MAX_REAL_GW_WITH_RESULTS else 0
    avail_5 = min(5, max(0, MAX_REAL_GW_WITH_RESULTS - gw))

    def window_points(player_ids: list[int], start_gw: int, n_weeks: int) -> int:
        if not player_ids or n_weeks <= 0:
            return 0
        total = 0
        for g in range(start_gw, start_gw + n_weeks):
            pts = actual_points_map(conn, g)
            total += sum(pts.get(p, 0) for p in player_ids)
        return total

    result = {
        "gameweek": gw,
        "model_recommended": rec["recommended"],
        "model_transfer_in": model_in,
        "model_transfer_out": model_out,
        "model_hit_cost": model_hit_cost,
        "actual_transfer_in": actual_in,
        "actual_transfer_out": actual_out,
        "actual_hit_cost": actual_hit_cost,
        "followed_recommendation": followed_recommendation,
        "windows_available": {"next_1": avail_1, "next_5": avail_5},
    }

    if followed_recommendation:
        result["note"] = "followed the model's recommendation exactly (or both made no move) - no divergence to score"
        return result

    # Player-vs-player comparison (see REPORT.md methodology note): each
    # path's "forward player(s)" are whoever that path actually had in that
    # squad slot after this gameweek's decision. If a side made a transfer,
    # that's its incoming player(s). If a side made NO transfer while the
    # OTHER side proposed one, that side's forward player(s) are whoever the
    # other side's recommendation would have sold — i.e. the player actually
    # kept instead of being replaced (this was a real bug in an earlier
    # version of this script: a no-transfer side was compared against
    # nothing at all instead of against the player it kept).
    model_forward = model_in if model_in else actual_out
    actual_forward = actual_in if actual_in else model_out
    model_forward_cost = model_hit_cost
    actual_forward_cost = actual_hit_cost if actual_in else 0
    result["model_forward_players"] = model_forward
    result["actual_forward_players"] = actual_forward

    for label, n_weeks in [("next_1", avail_1), ("next_5", avail_5)]:
        model_pts = window_points(model_forward, gw + 1, n_weeks) - model_forward_cost
        actual_pts_total = window_points(actual_forward, gw + 1, n_weeks) - actual_forward_cost
        result[f"{label}_model_points_after_hit"] = model_pts if model_forward or model_forward_cost else None
        result[f"{label}_actual_points_after_hit"] = actual_pts_total if actual_forward or actual_forward_cost else None
        if (model_forward or model_forward_cost) and (actual_forward or actual_forward_cost):
            result[f"{label}_diff_actual_minus_model"] = actual_pts_total - model_pts

    return result


def sign_test(diffs: list[int]) -> dict:
    nonzero = [d for d in diffs if d != 0]
    n = len(nonzero)
    if n == 0:
        return {"n_nonzero": 0, "p_value": None, "note": "no non-equal gameweeks to test"}
    k = sum(1 for d in nonzero if d > 0)  # count favoring actual
    k_extreme = min(k, n - k)
    p_value = sum(math.comb(n, i) for i in range(0, k_extreme + 1)) * 2 / (2 ** n)
    p_value = min(1.0, p_value)
    return {"n_nonzero": n, "favoring_actual": k, "favoring_model": n - k, "p_value": round(p_value, 4)}


def bootstrap_mean_ci(diffs: list[int]) -> dict:
    random.seed(RNG_SEED)
    n = len(diffs)
    if n == 0:
        return {"point_estimate": None, "ci_95_low": None, "ci_95_high": None}
    means = []
    for _ in range(N_BOOTSTRAP):
        sample = [diffs[random.randrange(n)] for _ in range(n)]
        means.append(statistics.fmean(sample))
    means.sort()
    lo = means[int(0.025 * N_BOOTSTRAP)]
    hi = means[int(0.975 * N_BOOTSTRAP)]
    point = statistics.fmean(diffs)
    return {
        "point_estimate": round(point, 3),
        "ci_95_low": round(lo, 3),
        "ci_95_high": round(hi, 3),
        "excludes_zero": not (lo <= 0 <= hi),
        "n": n,
    }


def main() -> None:
    selected = json.loads(VALIDATION_DIR.joinpath("step2_selected_reports.json").read_text(encoding="utf-8"))
    conn = get_connection()

    lineup_results = {}
    transfer_results = {}
    for gw in ALL_GAMEWEEKS:
        info = selected.get(str(gw))
        report = load_report(info["file"])
        lineup_results[gw] = step2_3_lineup_and_captaincy(conn, gw, report)
        transfer_results[gw] = step4_transfers(conn, gw, report)

    conn.close()

    primary_lineup_diffs = [lineup_results[gw]["lineup_diff_actual_minus_model"] for gw in PRIMARY_GAMEWEEKS]
    primary_captaincy_diffs = [
        lineup_results[gw]["captaincy_diff_actual_minus_model"] for gw in PRIMARY_GAMEWEEKS
        if lineup_results[gw]["captaincy_diff_actual_minus_model"] is not None
    ]

    summary = {
        "lineup": {
            "diffs_by_gw": {gw: lineup_results[gw]["lineup_diff_actual_minus_model"] for gw in PRIMARY_GAMEWEEKS},
            "cumulative_actual_minus_model": sum(primary_lineup_diffs),
            "n_better": sum(1 for d in primary_lineup_diffs if d > 0),
            "n_worse": sum(1 for d in primary_lineup_diffs if d < 0),
            "n_equal": sum(1 for d in primary_lineup_diffs if d == 0),
            "sign_test": sign_test(primary_lineup_diffs),
            "bootstrap_ci": bootstrap_mean_ci(primary_lineup_diffs),
        },
        "captaincy": {
            "diffs_by_gw": {
                gw: lineup_results[gw]["captaincy_diff_actual_minus_model"] for gw in PRIMARY_GAMEWEEKS
            },
            "cumulative_actual_minus_model": sum(primary_captaincy_diffs),
            "n_better": sum(1 for d in primary_captaincy_diffs if d > 0),
            "n_worse": sum(1 for d in primary_captaincy_diffs if d < 0),
            "n_equal": sum(1 for d in primary_captaincy_diffs if d == 0),
            "sign_test": sign_test(primary_captaincy_diffs),
            "bootstrap_ci": bootstrap_mean_ci(primary_captaincy_diffs),
        },
    }

    # Transfer-level summary: only gameweeks with an actual divergence AND a
    # computable comparison on both sides (GW4 wildcard excluded; GW2 kept
    # separate in the appendix; GW10/11/12 followed the recommendation, so
    # there's no divergence to score there).
    primary_transfer_gws = [g for g in PRIMARY_GAMEWEEKS if g not in WILDCARD_GAMEWEEKS]
    divergent = [
        g for g in primary_transfer_gws
        if not transfer_results[g].get("followed_recommendation", True)
        and not transfer_results[g].get("no_move_either_side")
        and "next_5_diff_actual_minus_model" in transfer_results[g]
    ]
    next1_diffs = [transfer_results[g]["next_1_diff_actual_minus_model"] for g in divergent
                   if "next_1_diff_actual_minus_model" in transfer_results[g]]
    next5_diffs = [transfer_results[g]["next_5_diff_actual_minus_model"] for g in divergent
                   if "next_5_diff_actual_minus_model" in transfer_results[g]]
    summary["transfers"] = {
        "primary_gameweeks_considered": primary_transfer_gws,
        "divergent_gameweeks": divergent,
        "followed_recommendation_gameweeks": [g for g in primary_transfer_gws if transfer_results[g].get("followed_recommendation")],
        "next_1": {
            "diffs": dict(zip(divergent, next1_diffs)),
            "cumulative_actual_minus_model": sum(next1_diffs),
            "n_better": sum(1 for d in next1_diffs if d > 0),
            "n_worse": sum(1 for d in next1_diffs if d < 0),
            "n_equal": sum(1 for d in next1_diffs if d == 0),
            "sign_test": sign_test(next1_diffs),
        },
        "next_5": {
            "diffs": dict(zip(divergent, next5_diffs)),
            "cumulative_actual_minus_model": sum(next5_diffs),
            "n_better": sum(1 for d in next5_diffs if d > 0),
            "n_worse": sum(1 for d in next5_diffs if d < 0),
            "n_equal": sum(1 for d in next5_diffs if d == 0),
            "sign_test": sign_test(next5_diffs),
            "bootstrap_ci": bootstrap_mean_ci(next5_diffs),
        },
    }

    OUT_DIR.joinpath("lineup_results.json").write_text(json.dumps(lineup_results, indent=2), encoding="utf-8")
    OUT_DIR.joinpath("transfer_results.json").write_text(json.dumps(transfer_results, indent=2), encoding="utf-8")
    OUT_DIR.joinpath("summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\nTransfer summary:", json.dumps(summary["transfers"], indent=2))

    print("=== Lineup/captaincy per gameweek (primary GW4-12) ===")
    for gw in PRIMARY_GAMEWEEKS:
        r = lineup_results[gw]
        print(f"GW{gw}: model={r['model_lineup_points']} actual={r['actual_lineup_points']} "
              f"diff(actual-model)={r['lineup_diff_actual_minus_model']:+d}  captain_differs={r['captain_differs']}")
    print()
    print("Lineup summary:", json.dumps(summary["lineup"], indent=2))
    print()
    print("Captaincy summary:", json.dumps(summary["captaincy"], indent=2))
    print()
    print("=== Transfers per gameweek ===")
    for gw in ALL_GAMEWEEKS:
        print(f"GW{gw}:", json.dumps(transfer_results[gw]))


if __name__ == "__main__":
    main()
