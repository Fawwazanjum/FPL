"""Step 4: classify every lineup/captain/transfer divergence as news-driven,
judgement, or unclear (by hand, from the evidence in step3_evidence.json —
encoded below as data, not guessed), then compute points-by-category and
redo every interval at gameweek level with the overlap caveat applied.
Read-only; writes only inside analysis/overrides/.
"""
from __future__ import annotations

import json
import math
import random
import statistics
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
RNG_SEED = 20261203
N_BOOTSTRAP = 10000

# Each entry: (gameweek, event_type, points_diff_actual_minus_model, classification, note)
# classification in {"a_news", "b_judgement", "c_unclear"}
# Points-diff convention matches how each event type was already reported in
# REPORT.md: lineup_xi = marginal swap points (actual slot - model slot);
# captain = 2x-actual-points convention (NOT additive with lineup_xi - see
# methodology note); transfer = next_5 window diff net of each side's hit cost.
EVENTS = [
    (4, "lineup_xi", -1, "b_judgement",
     "Ampadu(model,7) vs Konsa(actual,6). Konsa had a rotation doubt in the "
     "earliest GW4-predicting report (Sep10) that was already CLEARED by the "
     "selected/compared report (Sep12) - the model's own recommendation had "
     "full current information and still preferred Ampadu."),
    (4, "captain", 12, "c_unclear",
     "B.Fernandes(model) vs Rogers(actual). B.Fernandes's set-piece note "
     "present in the Sep10 report is GONE in the Sep12 selected report - "
     "unclear whether this reflects a real change or file housekeeping; "
     "can't tell which, so can't tell if it explains the captaincy switch."),
    (5, "lineup_xi", -5, "b_judgement",
     "De Cuyper(model,6) vs Konsa(actual,1). No override/news difference for "
     "either player between the Sep15 and Sep17 reports, or in the current file."),
    (5, "captain", 8, "b_judgement",
     "B.Fernandes(model) vs Haaland(actual). No override/news for either player."),
    (5, "transfer_next5", -16, "b_judgement",
     "Model recommended a hit selling João Pedro+Elanga for Mykolenko+Mbeumo; "
     "actual = no transfer (kept João Pedro+Elanga). João Pedro's 'out' knee "
     "injury override WAS already present in the compared (Sep17) report - the "
     "actual decision to keep him ran AGAINST the recorded news, not because "
     "of information the model lacked."),
    (6, "lineup_xi", 14, "b_judgement",
     "Davis+Ampadu(model) vs Konsa+João Pedro(actual). João Pedro's override in "
     "the compared (Oct9) report explicitly said the Bournemouth game (GW6) was "
     "'likely too soon' - starting him anyway was a deliberate gamble against "
     "the model's own built-in injury doubt, not news-driven; he returned 12 pts. "
     "Davis/Ampadu/Konsa show no news either way."),
    (6, "transfer_next5", -3, "b_judgement",
     "Model wanted to bank Mbeumo+Isidor in for João Pedro+Elanga; actual = King "
     "in for Elanga (kept João Pedro, same injury context as above - his sale "
     "wasn't actually the point of divergence here, King vs Mbeumo/Isidor was). "
     "No news found for King/Mbeumo/Isidor."),
    (7, "lineup_xi", 11, "b_judgement",
     "Davis+Cherki(model) vs Konsa+King(actual). No news for any of the 4 "
     "players in either of the two same-day (Oct14) reports."),
    (7, "transfer_next5", -6, "b_judgement",
     "Model wanted to bank Groß+Tarkowski in for Rogers+Mykolenko; actual = "
     "Cherki+Mbeumo in for B.Fernandes+Ampadu. No news for any of the 8 players "
     "checked; both available reports were generated the same day (Oct14), "
     "~3 days before the Oct17 deadline, so this gap is less closely monitored "
     "than most - noted as a caveat, not reclassified."),
    (8, "lineup_xi", 6, "b_judgement",
     "João Pedro(model) vs King(actual). João Pedro's note in BOTH the Oct17 "
     "and Oct23 reports says his earlier knee issue was fully RESOLVED (played "
     "71 min, scored 12, GW6) - no injury explanation available for benching "
     "him in the model's own recommendation, and no news distinguishes King."),
    (8, "transfer_next5", -11, "b_judgement",
     "Model wanted to bank Tavernier in for King; actual = no transfer. No "
     "news found for Tavernier."),
    (9, "lineup_xi", 6, "b_judgement",
     "Ødegaard(model) vs Rogers(actual). Both show only routine, unchanged "
     "midweek-appearance context, no status/role news differs."),
    (9, "transfer_next5", -4, "b_judgement",
     "Model wanted Tavernier+Isak in for Rogers+João Pedro; actual = Van Hecke+"
     "Isak in for Mykolenko+João Pedro. João Pedro's NEW thigh injury (first "
     "appears 28 Oct, between the Oct27 and Oct30 reports) explains why BOTH "
     "sides sell him - that's not the divergence. The actual divergence "
     "(Tavernier vs Van Hecke in; Rogers vs Mykolenko out) has no news evidence "
     "either way."),
    (10, "captain", 12, "b_judgement",
     "Haaland(model) vs Isak(actual). No override/news differs for either "
     "player between reports; this matches the conversation record of an "
     "explicit opponent-adjusted-form judgement call, not a news override."),
    (11, "captain", -6, "b_judgement",
     "Isak(model) vs Haaland(actual). No override/news differs for either "
     "player across the 5 reports spanning Nov9-20."),
    (12, "lineup_xi", 0, "b_judgement",
     "Ødegaard(model) vs Mbeumo(actual). Mbeumo's managerial-change note is "
     "IDENTICAL in both the earliest and selected GW12-predicting reports - "
     "not new information, and nothing distinguishes Ødegaard either."),
]

APPENDIX_EVENTS = [
    (2, "transfer_next5", -31, "a_news",
     "Model wanted an aggressive 4-player hit; actual = one simple swap. "
     "Between the earliest (Aug25) and selected (Aug28) reports, THREE of the "
     "model's four proposed sales (Jacquet, James, Pedro Porro) gained fresh, "
     "dated news arguing AGAINST selling them (Jacquet: 'expect regular "
     "starts, not a squad-depth piece'; Pedro Porro: 'trending back to "
     "nailed-on'), while the actual target (Mac Allister) gained fresh "
     "negative news ('two consecutive predicted omissions is stronger "
     "evidence than the earlier 40% estimate'). This is the one event in the "
     "whole dataset with direct, dated, multi-player evidence of news "
     "appearing between report generation and the actual decision."),
]


def sign_test(diffs: list[int]) -> dict:
    nonzero = [d for d in diffs if d != 0]
    n = len(nonzero)
    if n == 0:
        return {"n_nonzero": 0, "p_value": None}
    k = sum(1 for d in nonzero if d > 0)
    k_extreme = min(k, n - k)
    p_value = min(1.0, sum(math.comb(n, i) for i in range(0, k_extreme + 1)) * 2 / (2 ** n))
    return {"n_nonzero": n, "favoring_actual": k, "favoring_model": n - k, "p_value": round(p_value, 4)}


def bootstrap_mean_ci(diffs: list[int]) -> dict:
    random.seed(RNG_SEED)
    n = len(diffs)
    if n == 0:
        return {"point_estimate": None}
    means = []
    for _ in range(N_BOOTSTRAP):
        sample = [diffs[random.randrange(n)] for _ in range(n)]
        means.append(statistics.fmean(sample))
    means.sort()
    lo, hi = means[int(0.025 * N_BOOTSTRAP)], means[int(0.975 * N_BOOTSTRAP)]
    point = statistics.fmean(diffs)
    return {"point_estimate": round(point, 3), "ci_95_low": round(lo, 3), "ci_95_high": round(hi, 3),
            "excludes_zero": not (lo <= 0 <= hi), "n": n}


def main() -> None:
    margins = json.loads((OUT_DIR / ".." / "validation" / "step2_selected_reports.json").read_text(encoding="utf-8"))

    by_class = {"a_news": [], "b_judgement": [], "c_unclear": []}
    by_type_class = {}
    for gw, etype, pts, cls, note in EVENTS:
        by_class[cls].append((gw, etype, pts))
        by_type_class.setdefault(etype, {}).setdefault(cls, []).append(pts)

    summary = {
        "margins_minutes": {gw: margins[str(gw)]["margin_minutes"] for gw in [2, 4, 5, 6, 7, 8, 9, 10, 11, 12] if margins.get(str(gw))},
        "primary_events_by_classification": {
            cls: {"n": len(v), "points_sum": sum(p for _, _, p in v), "events": v} for cls, v in by_class.items()
        },
        "primary_by_type_and_classification": {
            etype: {cls: {"n": len(v), "sum": sum(v)} for cls, v in d.items()} for etype, d in by_type_class.items()
        },
        "appendix_gw2": APPENDIX_EVENTS,
    }

    # Gameweek-level intervals, redone with independence noted
    lineup_xi_diffs = [p for gw, t, p, c, n in EVENTS if t == "lineup_xi"]
    captain_diffs = [p for gw, t, p, c, n in EVENTS if t == "captain"]
    transfer_diffs = [p for gw, t, p, c, n in EVENTS if t == "transfer_next5"]

    summary["gameweek_level_lineup_xi"] = {
        "diffs": lineup_xi_diffs, "sign_test": sign_test(lineup_xi_diffs), "bootstrap_ci": bootstrap_mean_ci(lineup_xi_diffs),
        "independence_note": "Each gameweek's lineup-XI diff is computed from that single gameweek's own actual results only - no overlap with any other gameweek's diff. Bootstrap/sign-test both justified.",
    }
    summary["gameweek_level_captain"] = {
        "diffs": captain_diffs, "sign_test": sign_test(captain_diffs), "bootstrap_ci": bootstrap_mean_ci(captain_diffs),
        "independence_note": "Same as lineup-XI: each gameweek's captaincy diff uses only that single gameweek's result. Justified.",
    }
    summary["gameweek_level_transfer_next5"] = {
        "diffs": transfer_diffs, "sign_test": sign_test(transfer_diffs),
        "bootstrap_ci_DROPPED": "Not computed/not justified - see independence_note.",
        "independence_note": (
            "The 5 divergent gameweeks' next-5 windows overlap heavily in which real "
            "result-gameweeks they sum (GW5->GW6-10, GW6->GW7-11, GW7->GW8-12, "
            "GW8->GW9-12, GW9->GW10-12 all share multiple gameweeks). These are not "
            "independent draws, so a bootstrap CI across them would overstate precision. "
            "Replaced with the plain counts and a sign test only, per instruction."
        ),
    }

    OUT_DIR.joinpath("step4_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=== Points by classification (primary GW4-12) ===")
    for cls, d in summary["primary_events_by_classification"].items():
        print(f"  {cls}: n={d['n']} sum={d['points_sum']}")
    print("\n=== By type x classification ===")
    for etype, d in summary["primary_by_type_and_classification"].items():
        print(f"  {etype}: {d}")
    print("\n=== Gameweek-level lineup-XI ===", summary["gameweek_level_lineup_xi"]["sign_test"], summary["gameweek_level_lineup_xi"]["bootstrap_ci"])
    print("=== Gameweek-level captain ===", summary["gameweek_level_captain"]["sign_test"], summary["gameweek_level_captain"]["bootstrap_ci"])
    print("=== Gameweek-level transfer (next_5) - counts+sign test only ===", summary["gameweek_level_transfer_next5"]["sign_test"])
    print("\n=== Appendix GW2 ===", APPENDIX_EVENTS)


if __name__ == "__main__":
    main()
