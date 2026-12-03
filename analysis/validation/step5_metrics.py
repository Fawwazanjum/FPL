"""Step 5: all metrics (MAE/RMSE/bias, Spearman, top-10 overlap, bootstrap CI),
computed from backtest_rows.json (itself produced read-only from reports/*.json
and data/fpl_model.db — see step3_6_backtest.py). Writes only inside
analysis/validation/.
"""
from __future__ import annotations

import json
import random
import statistics
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
PREDICTORS = ["pred_model", "pred_l5", "pred_season", "pred_posavg"]
PREDICTOR_LABELS = {
    "pred_model": "Model (xpts_next_gw)",
    "pred_l5": "Baseline (a): last-5-GW avg",
    "pred_season": "Baseline (b): season-to-date per-appearance avg",
    "pred_posavg": "Baseline (c): position-wide avg (dumb baseline)",
}
POSITIONS = ("GKP", "DEF", "MID", "FWD")
PRIMARY_GAMEWEEKS = [4, 5, 6, 7, 8, 9, 10, 11, 12]
APPENDIX_GAMEWEEKS = [2]
ERA_B = {4, 5, 6, 7, 8, 9, 10}
ERA_C = {11, 12}
P_FULL_THRESHOLD = 0.7
RNG_SEED = 20261203
N_BOOTSTRAP = 10000


def load_rows() -> list[dict]:
    return json.loads(OUT_DIR.joinpath("backtest_rows.json").read_text(encoding="utf-8"))


def mae_rmse_bias(rows: list[dict], pred_key: str) -> dict:
    errors = [r["actual"] - r[pred_key] for r in rows]
    n = len(errors)
    if n == 0:
        return {"n": 0, "mae": None, "rmse": None, "bias": None}
    mae = statistics.fmean(abs(e) for e in errors)
    rmse = statistics.fmean(e * e for e in errors) ** 0.5
    bias = statistics.fmean(errors)
    return {"n": n, "mae": round(mae, 4), "rmse": round(rmse, 4), "bias": round(bias, 4)}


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


def filter_rows(rows, gameweeks=None, pop2_only=False, position=None, era=None):
    out = rows
    if gameweeks is not None:
        gwset = set(gameweeks)
        out = [r for r in out if r["gameweek"] in gwset]
    if pop2_only:
        out = [r for r in out if (r["p_full"] or 0) >= P_FULL_THRESHOLD]
    if position is not None:
        out = [r for r in out if r["position"] == position]
    if era is not None:
        out = [r for r in out if r["era"] == era]
    return out


def metrics_table(rows: list[dict]) -> dict:
    return {pred: mae_rmse_bias(rows, pred) for pred in PREDICTORS}


def spearman_by_position_per_gw(rows: list[dict], gameweeks: list[int]) -> dict:
    result = {}
    for gw in gameweeks:
        gw_rows = [r for r in rows if r["gameweek"] == gw]
        result[gw] = {}
        for pos in POSITIONS:
            pos_rows = [r for r in gw_rows if r["position"] == pos]
            actual = [r["actual"] for r in pos_rows]
            entry = {}
            for pred in PREDICTORS:
                predvals = [r[pred] for r in pos_rows]
                entry[pred] = spearman(predvals, actual)
            entry["n"] = len(pos_rows)
            result[gw][pos] = entry
    return result


def pooled_spearman_avg(spearman_table: dict, gameweeks: list[int]) -> dict:
    """Simple (unweighted) mean of the per-gameweek Spearman coefficients per
    position/predictor, across the given gameweeks — explicitly a descriptive
    aggregation, not a re-pooling of raw ranks across weeks (which would mix
    week-relative ranks incorrectly)."""
    out = {}
    for pos in POSITIONS:
        out[pos] = {}
        for pred in PREDICTORS:
            vals = [spearman_table[gw][pos][pred] for gw in gameweeks if spearman_table[gw][pos][pred] is not None]
            out[pos][pred] = round(statistics.fmean(vals), 4) if vals else None
    return out


def top10_overlap(rows: list[dict], gameweeks: list[int]) -> dict:
    """For each gameweek/position/predictor: how many of that predictor's own
    top-10-by-prediction are also in the ACTUAL top-10 for that position that
    gameweek (ties at the 10th rank broken by player_id for determinism)."""
    per_gw = {}
    totals = {pred: {"hits": 0, "slots": 0} for pred in PREDICTORS}
    for gw in gameweeks:
        gw_rows = [r for r in rows if r["gameweek"] == gw]
        per_gw[gw] = {}
        for pos in POSITIONS:
            pos_rows = [r for r in gw_rows if r["position"] == pos]
            if not pos_rows:
                continue
            actual_top10 = {
                r["player_id"]
                for r in sorted(pos_rows, key=lambda r: (-r["actual"], r["player_id"]))[:10]
            }
            entry = {"n_pool": len(pos_rows), "actual_top10_size": len(actual_top10)}
            for pred in PREDICTORS:
                pred_top10 = {
                    r["player_id"]
                    for r in sorted(pos_rows, key=lambda r: (-(r[pred] or 0), r["player_id"]))[:10]
                }
                hits = len(pred_top10 & actual_top10)
                entry[pred] = {"hits": hits, "slots": len(pred_top10)}
                totals[pred]["hits"] += hits
                totals[pred]["slots"] += len(pred_top10)
            per_gw[gw][pos] = entry
    return {"per_gameweek": per_gw, "totals": totals}


def bootstrap_mae_diff(rows: list[dict], best_baseline_key: str) -> dict:
    random.seed(RNG_SEED)
    n = len(rows)
    diffs = []
    model_errors = [abs(r["actual"] - r["pred_model"]) for r in rows]
    base_errors = [abs(r["actual"] - r[best_baseline_key]) for r in rows]
    indices = list(range(n))
    for _ in range(N_BOOTSTRAP):
        sample = [random.randrange(n) for _ in range(n)]
        mae_model = statistics.fmean(model_errors[i] for i in sample)
        mae_base = statistics.fmean(base_errors[i] for i in sample)
        diffs.append(mae_model - mae_base)
    diffs.sort()
    lo = diffs[int(0.025 * N_BOOTSTRAP)]
    hi = diffs[int(0.975 * N_BOOTSTRAP)]
    point = statistics.fmean(model_errors) - statistics.fmean(base_errors)
    return {
        "baseline_compared": best_baseline_key,
        "point_estimate_model_minus_baseline_mae": round(point, 4),
        "ci_95_low": round(lo, 4),
        "ci_95_high": round(hi, 4),
        "excludes_zero": not (lo <= 0 <= hi),
        "n_bootstrap": N_BOOTSTRAP,
        "n_rows": n,
    }


def main() -> None:
    rows = load_rows()
    results = {}

    primary_pop1 = filter_rows(rows, gameweeks=PRIMARY_GAMEWEEKS)
    primary_pop2 = filter_rows(rows, gameweeks=PRIMARY_GAMEWEEKS, pop2_only=True)
    appendix_pop1 = filter_rows(rows, gameweeks=APPENDIX_GAMEWEEKS)
    appendix_pop2 = filter_rows(rows, gameweeks=APPENDIX_GAMEWEEKS, pop2_only=True)

    results["sample_sizes"] = {
        "primary_pop1_n": len(primary_pop1),
        "primary_pop2_n": len(primary_pop2),
        "appendix_pop1_n": len(appendix_pop1),
        "appendix_pop2_n": len(appendix_pop2),
        "primary_gameweeks": PRIMARY_GAMEWEEKS,
        "appendix_gameweeks": APPENDIX_GAMEWEEKS,
    }

    results["pooled_pop1"] = metrics_table(primary_pop1)
    results["pooled_pop2"] = metrics_table(primary_pop2)
    results["appendix_pop1"] = metrics_table(appendix_pop1)
    results["appendix_pop2"] = metrics_table(appendix_pop2)

    results["by_gameweek_pop1"] = {
        gw: {"n": len(filter_rows(rows, gameweeks=[gw])), **metrics_table(filter_rows(rows, gameweeks=[gw]))}
        for gw in PRIMARY_GAMEWEEKS + APPENDIX_GAMEWEEKS
    }

    results["by_position_pop1"] = {
        pos: metrics_table(filter_rows(primary_pop1, position=pos)) for pos in POSITIONS
    }
    results["by_position_pop2"] = {
        pos: metrics_table(filter_rows(primary_pop2, position=pos)) for pos in POSITIONS
    }

    era_b_rows = filter_rows(rows, gameweeks=sorted(ERA_B))
    era_c_rows = filter_rows(rows, gameweeks=sorted(ERA_C))
    results["era_b"] = {"n": len(era_b_rows), "n_gameweeks": len(ERA_B), **metrics_table(era_b_rows)}
    results["era_c"] = {"n": len(era_c_rows), "n_gameweeks": len(ERA_C), **metrics_table(era_c_rows)}

    spearman_all = spearman_by_position_per_gw(rows, PRIMARY_GAMEWEEKS + APPENDIX_GAMEWEEKS)
    results["spearman_by_gw_position"] = spearman_all
    results["spearman_pooled_primary"] = pooled_spearman_avg(spearman_all, PRIMARY_GAMEWEEKS)
    results["spearman_pooled_appendix"] = pooled_spearman_avg(spearman_all, APPENDIX_GAMEWEEKS)

    results["top10_overlap_primary"] = top10_overlap(rows, PRIMARY_GAMEWEEKS)
    results["top10_overlap_appendix"] = top10_overlap(rows, APPENDIX_GAMEWEEKS)

    # Determine best baseline on primary pop1 pooled MAE, then bootstrap
    pop1_mae = {k: v["mae"] for k, v in results["pooled_pop1"].items() if k != "pred_model"}
    best_baseline_key = min(pop1_mae, key=lambda k: pop1_mae[k])
    results["best_baseline_key"] = best_baseline_key
    results["bootstrap_model_vs_best_baseline"] = bootstrap_mae_diff(primary_pop1, best_baseline_key)

    # Same, but restricted to population 2 (p_full >= 0.7) — the "best"
    # baseline can differ by population, so this is recomputed, not reused.
    pop2_mae = {k: v["mae"] for k, v in results["pooled_pop2"].items() if k != "pred_model"}
    best_baseline_key_pop2 = min(pop2_mae, key=lambda k: pop2_mae[k])
    results["best_baseline_key_pop2"] = best_baseline_key_pop2
    results["bootstrap_model_vs_best_baseline_pop2"] = bootstrap_mae_diff(primary_pop2, best_baseline_key_pop2)

    OUT_DIR.joinpath("step5_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("Wrote step5_results.json")
    print("\nPooled primary (GW4-12), population 1 (all players with a result):")
    for k, v in results["pooled_pop1"].items():
        print(f"  {PREDICTOR_LABELS[k]:55s} n={v['n']:4d}  MAE={v['mae']:.3f}  RMSE={v['rmse']:.3f}  bias={v['bias']:+.3f}")
    print(f"\nBest baseline by pooled MAE: {PREDICTOR_LABELS[best_baseline_key]}")
    bs = results["bootstrap_model_vs_best_baseline"]
    print(f"Bootstrap model-minus-best-baseline MAE: {bs['point_estimate_model_minus_baseline_mae']:+.3f} "
          f"95% CI [{bs['ci_95_low']:+.3f}, {bs['ci_95_high']:+.3f}]  excludes_zero={bs['excludes_zero']}")
    print(f"\nBest baseline (pop2, p_full>=0.7) by pooled MAE: {PREDICTOR_LABELS[best_baseline_key_pop2]}")
    bs2 = results["bootstrap_model_vs_best_baseline_pop2"]
    print(f"Bootstrap (pop2) model-minus-best-baseline MAE: {bs2['point_estimate_model_minus_baseline_mae']:+.3f} "
          f"95% CI [{bs2['ci_95_low']:+.3f}, {bs2['ci_95_high']:+.3f}]  excludes_zero={bs2['excludes_zero']}")


if __name__ == "__main__":
    main()
