"""Steps 3-6: baselines, evaluation populations, metrics, report + CSV.

Read-only with respect to the existing model: this script only READS
reports/*.json and data/fpl_model.db, and WRITES solely inside
analysis/validation/. No existing file is modified. Pure stdlib (no numpy/
pandas/scipy available in this environment) - baselines, MAE/RMSE/bias,
Spearman rank correlation and the bootstrap CI are all hand-implemented below.
"""
from __future__ import annotations

import csv
import json
import random
import sqlite3
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS_DIR = ROOT / "reports"
DB_PATH = ROOT / "data" / "fpl_model.db"
OUT_DIR = Path(__file__).resolve().parent

PRIMARY_GAMEWEEKS = [4, 5, 6, 7, 8, 9, 10, 11, 12]  # GW4-12, per user instruction
APPENDIX_GAMEWEEKS = [2]  # reported separately, not pooled
ALL_GAMEWEEKS = APPENDIX_GAMEWEEKS + PRIMARY_GAMEWEEKS

ERA_B = {4, 5, 6, 7, 8, 9, 10}   # pre-recent-form-blend code
ERA_C = {11, 12}                 # post-recent-form-blend (uncommitted, 20 Nov) code

P_FULL_THRESHOLD = 0.7
POSITIONS = ("GKP", "DEF", "MID", "FWD")
RNG_SEED = 20261203  # fixed for reproducibility of the bootstrap
N_BOOTSTRAP = 10000


def load_selected_reports() -> dict[int, str]:
    sel = json.loads(OUT_DIR.joinpath("step2_selected_reports.json").read_text(encoding="utf-8"))
    out = {}
    for gw_str, info in sel.items():
        if info is None:
            continue
        out[int(gw_str)] = info["file"]
    return out


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def actual_results_for_gw(conn: sqlite3.Connection, gw: int) -> dict[int, dict]:
    rows = conn.execute(
        "SELECT player_id, total_points, minutes FROM player_gw_history WHERE gameweek = ?", (gw,)
    ).fetchall()
    return {r["player_id"]: {"actual": r["total_points"] or 0, "minutes": r["minutes"] or 0} for r in rows}


def player_history_before(conn: sqlite3.Connection, player_id: int, gw: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT gameweek, total_points, minutes FROM player_gw_history WHERE player_id = ? AND gameweek < ? ORDER BY gameweek",
        (player_id, gw),
    ).fetchall()


def latest_position_map(conn: sqlite3.Connection) -> dict[int, str]:
    elem_to_pos = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
    rows = conn.execute(
        "SELECT player_id, element_type FROM player_snapshots AS ps "
        "WHERE gameweek = (SELECT MAX(gameweek) FROM player_snapshots AS ps2 WHERE ps2.player_id = ps.player_id)"
    ).fetchall()
    return {r["player_id"]: elem_to_pos.get(r["element_type"], "MID") for r in rows}


def position_wide_rate_before(conn: sqlite3.Connection, gw: int, position_map: dict[int, str]) -> dict[str, float]:
    """Dumb baseline (c): mean points-per-appearance, pooled across ALL
    players at that position (not just the scoped report pool), over every
    completed gameweek strictly before `gw`. Recomputed per target gameweek
    so it only ever uses pre-deadline data."""
    rows = conn.execute(
        "SELECT player_id, total_points FROM player_gw_history WHERE gameweek < ? AND minutes > 0", (gw,)
    ).fetchall()
    sums: dict[str, list[int]] = {p: [] for p in POSITIONS}
    for r in rows:
        pos = position_map.get(r["player_id"])
        if pos in sums:
            sums[pos].append(r["total_points"] or 0)
    return {pos: (statistics.fmean(vals) if vals else 0.0) for pos, vals in sums.items()}


def baseline_l5(history: list[sqlite3.Row]) -> tuple[float, bool]:
    """(a): mean total_points over the previous 5 gameweek ROWS (whether the
    player appeared or not - an unused-bench 0 counts as a real data point,
    since the row exists because their team played). Fewer than 5 rows: use
    however many exist. Zero rows: fallback flagged True (caller substitutes
    the position-wide average)."""
    last5 = history[-5:]
    if not last5:
        return 0.0, True
    return statistics.fmean(r["total_points"] or 0 for r in last5), False


def baseline_season(history: list[sqlite3.Row]) -> tuple[float, bool]:
    """(b): mean total_points per APPEARANCE (minutes > 0) over the whole
    season to date. Zero appearances before this gameweek: fallback flagged."""
    appeared = [r["total_points"] or 0 for r in history if (r["minutes"] or 0) > 0]
    if not appeared:
        return 0.0, True
    return statistics.fmean(appeared), False


def spearman(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 2:
        return None

    def ranks(vals: list[float]) -> list[float]:
        order = sorted(range(len(vals)), key=lambda i: vals[i])
        r = [0.0] * len(vals)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
                j += 1
            avg_rank = (i + j) / 2 + 1
            for k in range(i, j + 1):
                r[order[k]] = avg_rank
            i = j + 1
        return r

    rx, ry = ranks(xs), ranks(ys)
    if statistics.pstdev(rx) == 0 or statistics.pstdev(ry) == 0:
        return None
    mean_x, mean_y = statistics.fmean(rx), statistics.fmean(ry)
    cov = sum((a - mean_x) * (b - mean_y) for a, b in zip(rx, ry)) / n
    return cov / (statistics.pstdev(rx) * statistics.pstdev(ry))


def mae_rmse_bias(pairs: list[tuple[float, float]]) -> tuple[float, float, float]:
    # pairs = (actual, predicted)
    errors = [a - p for a, p in pairs]
    mae = statistics.fmean(abs(e) for e in errors)
    rmse = statistics.fmean(e * e for e in errors) ** 0.5
    bias = statistics.fmean(errors)
    return mae, rmse, bias


def main() -> None:
    conn = get_connection()
    selected = load_selected_reports()
    position_map = latest_position_map(conn)

    rows: list[dict] = []  # one row per player-gameweek, all info needed downstream

    for gw in ALL_GAMEWEEKS:
        report_file = selected.get(gw)
        if report_file is None:
            print(f"GW{gw}: no selected report, skipping")
            continue
        report = json.loads((REPORTS_DIR / report_file).read_text(encoding="utf-8"))
        xpts_by_player = report["analysis"]["xpts_by_player"]
        actuals = actual_results_for_gw(conn, gw)
        pos_rates = position_wide_rate_before(conn, gw, position_map)

        for pid_str, pred in xpts_by_player.items():
            pid = int(pid_str)
            actual_row = actuals.get(pid)
            if actual_row is None:
                continue  # no recorded result this gameweek for this player -> excluded, not scored as 0
            history = player_history_before(conn, pid, gw)
            l5_val, l5_fallback = baseline_l5(history)
            season_val, season_fallback = baseline_season(history)
            position = pred.get("position") or position_map.get(pid, "MID")
            pos_val = pos_rates.get(position, 0.0)
            if l5_fallback:
                l5_val = pos_val
            if season_fallback:
                season_val = pos_val

            rows.append({
                "gameweek": gw,
                "player_id": pid,
                "web_name": pred.get("web_name"),
                "position": position,
                "p_full": pred.get("p_full_involvement"),
                "actual": actual_row["actual"],
                "pred_model": pred.get("xpts_next_gw"),
                "pred_l5": round(l5_val, 4),
                "pred_l5_fallback": l5_fallback,
                "pred_season": round(season_val, 4),
                "pred_season_fallback": season_fallback,
                "pred_posavg": round(pos_val, 4),
                "era": "B" if gw in ERA_B else ("C" if gw in ERA_C else "appendix"),
            })

    conn.close()

    # Save raw rows as CSV
    csv_path = OUT_DIR / "backtest_rows.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} player-gameweek rows to {csv_path}")

    OUT_DIR.joinpath("backtest_rows.json").write_text(json.dumps(rows), encoding="utf-8")
    print("Also saved backtest_rows.json for the report-writing step.")


if __name__ == "__main__":
    main()
