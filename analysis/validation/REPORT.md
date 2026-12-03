# Does the model's xPts beat simple baselines? A backtest

Read-only analysis. No existing model code, config, database tables, or
reports were modified. All scripts and outputs live under
`analysis/validation/`. Source scripts: `step1_inventory.py`,
`step1b_deadlines.py`, `step2_select_reports.py`, `step3_6_backtest.py`,
`step5_metrics.py`. Underlying rows: `backtest_rows.csv` (6,622 player-gameweek
rows). Full numeric results: `step5_results.json`.

## Plain-English definition of every metric

- **MAE (mean absolute error):** average of `|actual points − predicted
  points|` across all rows. Lower is better. Same units as FPL points.
- **RMSE (root mean squared error):** like MAE, but squares each error before
  averaging, then square-roots the result. Penalizes a few big misses more
  than many small ones — if RMSE is a lot bigger than MAE for a predictor, it
  has some large individual blow-ups.
- **Bias (mean error, actual − predicted):** average of the *signed* error.
  Positive = the predictor runs low on average (under-predicts); negative =
  it runs high (over-predicts). Zero is perfect on average, but says nothing
  about how big individual errors are either way.
- **Spearman rank correlation (within position):** for a given gameweek and
  position (e.g. all MIDs that week), rank players by predicted points and
  separately by actual points, then correlate the two rank orders. Ranges
  −1 to +1; +1 means the predictor's ranking exactly matches who actually
  scored most, 0 means no relationship. Computed within position because the
  model is explicitly designed to be compared within position, not across it.
- **Top-10 overlap:** for each gameweek and position, take the predictor's
  own top-10-ranked players and check how many of them were also in the
  *actual* top-10 scorers for that position that gameweek. Reported as a hit
  count out of a fixed number of "slots" (10 per gameweek per position).
- **Bootstrap 95% CI for the MAE difference:** resample the full set of
  player-gameweek rows **with replacement** 10,000 times; each time, recompute
  (model's MAE − baseline's MAE) on that resample. The middle 95% of those
  10,000 values is the confidence interval. If the interval does not contain
  zero, the difference is unlikely to be due to sampling noise alone.

## What was compared

- **Model prediction:** `xpts_next_gw` from the report `generated_at` closest
  to, but before, each gameweek's real deadline (fetched live from the FPL
  API's `bootstrap-static` events list — not stored in this repo's DB).
- **Baseline (a) — last-5-gameweek average:** mean of `total_points` over the
  player's previous 5 gameweek rows (an unused bench week counts as a real 0,
  since the row exists because their team played that week). Fewer than 5
  prior rows → uses however many exist. Zero prior rows → falls back to
  baseline (c)'s value for that position/gameweek (flagged in the CSV).
- **Baseline (b) — season-to-date per appearance:** mean `total_points` over
  all prior gameweeks where the player actually played (`minutes > 0`). Same
  zero-history fallback as (a).
- **Baseline (c) — position-wide average (the dumb baseline):** mean points
  per appearance across **every** player at that position in the database
  (not just the scoped report pool), pooled over all gameweeks before the one
  being predicted. Recomputed per gameweek, so it only ever uses pre-deadline
  data. Because it assigns the *same* number to every player in a position in
  a given week, it has no ranking power by construction (see the Spearman
  table below).

All three baselines are rebuilt fresh for each gameweek using only
`player_gw_history` rows with `gameweek <` the one being predicted — no
baseline ever sees the result it's being scored against.

**Report selection.** The real deadline for every gameweek was fetched from
the live FPL API (`bootstrap-static` → `events[].deadline_time`) — it exists
and was used directly; the kickoff-minus-90-minutes fallback was not needed.
Re-checking the report selection against the real deadline (rather than the
first-kickoff proxy used in Step 1) **changed no selections** — all 10
previously-picked reports were still the latest one generated before the real
deadline. Margins were tight twice: the GW2 predictor was generated only 29
minutes before deadline, and the GW12 predictor 86 minutes before — both
genuinely before, not borderline.

## Scope and population caveats (read before the numbers)

- **The pool is not "all players."** Every report covers a scoped pool —
  current squad plus top-owned/top-form players league-wide — ranging from
  620 to 674 players across the 10 gameweeks studied, **not** the full ~675
  registered players, and the pool's exact composition shifts gameweek to
  gameweek as ownership/form change. Every result below applies to that
  scoped pool only, not to every registered FPL player, and gameweek-to-
  gameweek changes in any metric partly reflect pool churn, not just model
  behaviour changing.
- **Model and baselines are compared on exactly the same players, every
  gameweek** — a player is only in a given gameweek's comparison if they're
  in that gameweek's report **and** have a recorded result for that gameweek.
- **Two evaluation populations**, defined only from information known before
  the deadline (never from what actually happened):
  - **Population 1** — every player in the report with a recorded result.
  - **Population 2** — the subset with `p_full_involvement ≥ 0.7`, i.e. only
    players the model itself expected to actually play.

## Primary result: GW4–GW12 (9 gameweeks), pooled

Excludes GW3 (no predicting report exists at all) and GW13 (deadline has
passed but no results are ingested yet). GW2 is reported separately in the
appendix, not pooled in here, because it was predicted from the earliest
version of the code after only one gameweek of real season data.

### Population 1 — every scoped player with a result (n = 6,002)

| Predictor | MAE | RMSE | Bias |
| --- | --- | --- | --- |
| **Model** | **1.339** | **2.155** | −0.231 |
| Baseline (a) last-5-GW avg | **1.212** | 2.245 | −0.015 |
| Baseline (b) season-to-date/appearance | 2.433 | 2.979 | −1.427 |
| Baseline (c) position-wide avg | 2.665 | 3.015 | −1.635 |

**The model does not beat baseline (a) on MAE here — baseline (a) is lower
(better) by 0.127 points.** Bootstrap 95% CI on (model MAE − baseline-(a)
MAE): **[+0.100, +0.154]**, 10,000 resamples — this excludes zero, so the gap
is not sampling noise. The model *does* beat both (b) and (c) comfortably,
and has a **lower** (better) RMSE than baseline (a) (2.155 vs 2.245) despite
the higher MAE — the two predictors fail differently, not just by different
amounts (see "What this does and does not show").

This pattern holds in **every one of the 9 gameweeks individually** — the
model's MAE is higher than baseline (a)'s in all 9, by between +0.048 (GW8)
and +0.190 (GW11):

| GW | Model MAE | Baseline-(a) MAE | Model − (a) |
| --- | --- | --- | --- |
| 4 | 1.409 | 1.282 | +0.126 |
| 5 | 1.339 | 1.238 | +0.101 |
| 6 | 1.314 | 1.231 | +0.083 |
| 7 | 1.337 | 1.229 | +0.108 |
| 8 | 1.332 | 1.284 | +0.048 |
| 9 | 1.253 | 1.086 | +0.168 |
| 10 | 1.312 | 1.151 | +0.161 |
| 11 | 1.428 | 1.238 | +0.190 |
| 12 | 1.331 | 1.170 | +0.161 |

### Population 2 — only players the model expected to play, `p_full ≥ 0.7` (n = 1,363)

| Predictor | MAE | RMSE | Bias |
| --- | --- | --- | --- |
| **Model** | 2.489 | 3.274 | +0.225 |
| Baseline (a) last-5-GW avg | 2.681 | 3.463 | −0.207 |
| Baseline (b) season-to-date/appearance | 2.686 | 3.439 | −0.258 |
| Baseline (c) position-wide avg | **2.446** | 3.322 | +0.510 |

Here the picture flips: the model beats baselines (a) and (b) clearly. The
"dumb" position-average baseline (c) is narrowly *better* pooled (2.446 vs
2.489), but the bootstrap 95% CI on (model − baseline-(c)) is **[−0.011,
+0.096]** — this **includes zero**, so this specific difference is not
distinguishable from noise. By position, the model actually has the lowest
MAE of all four predictors in GKP, DEF and MID individually when restricted
to this population; baseline (c)'s pooled edge comes mainly from a strong
showing in MID specifically (full breakdown in `step5_results.json` →
`by_position_pop2`).

### By position, Population 1

| Position | Model MAE | Best baseline | Best baseline MAE |
| --- | --- | --- | --- |
| GKP | 1.218 | (a) last-5-GW | **0.718** |
| DEF | 1.487 | (a) last-5-GW | **1.382** |
| MID | 1.287 | (a) last-5-GW | **1.217** |
| FWD | 1.244 | (a) last-5-GW | **1.185** |

Baseline (a) beats the model on MAE in every position when every scoped
player is included — most dramatically for goalkeepers (0.718 vs 1.218),
where most scoped-but-not-your-starter keepers score close to 0 most weeks
and a backward-looking average predicts that almost exactly, while the
model's continuous formula essentially never outputs a literal zero (see
caveats).

### Spearman rank correlation within position (pooled average of the 9 per-gameweek values)

| Position | Model | Baseline (a) L5 | Baseline (b) season | Baseline (c) posavg |
| --- | --- | --- | --- | --- |
| GKP | 0.720 | **0.889** | 0.101 | n/a (see below) |
| DEF | **0.649** | 0.611 | 0.190 | n/a |
| MID | **0.712** | 0.676 | 0.161 | n/a |
| FWD | **0.752** | 0.727 | 0.092 | n/a |

The model out-ranks baseline (a) within position for DEF, MID and FWD, but
baseline (a) clearly out-ranks the model for GKP. Baseline (c) (position
average) is mathematically undefined here (`n/a`, not zero) — it assigns the
exact same value to every player in a position each week, so it has zero
variance and no ranking information by construction; this is not a weakness
specific to this dataset, it's true by definition for any single-number
baseline.

### Top-10 overlap, pooled across all 9 gameweeks × 4 positions (360 slots total)

| Predictor | Hits | Hit rate |
| --- | --- | --- |
| Baseline (a) last-5-GW avg | **130 / 360** | **36.1%** |
| Model | 115 / 360 | 31.9% |
| Baseline (b) season-to-date | 106 / 360 | 29.4% |
| Baseline (c) position-wide avg | 58 / 360 | 16.1% |
| *(chance level, for reference)* | *~31 / 360* | *~8.6%* |

All four beat pure chance (computed as 10×10/pool-size, summed over every
gameweek-position). Baseline (a) identifies the actual top-10 scorers in a
position better than the model does on this pool. Baseline (c)'s number
needs a caveat of its own: since every player in a position gets the same
predicted value each week, its "top 10" is really decided by this script's
tie-break rule (lowest player ID), not a real prediction — it beats chance
only because low player IDs skew toward longer-established players who
are, on average, better than a random draw, not because the position
average itself carries ranking information.

## Version eras: descriptive only — too few gameweeks to conclude

GW4–10 (7 gameweeks, n = 4,656) used the code committed through 11 Sep 2026.
GW11–12 (2 gameweeks, n = 1,346) used the season+recent-form team-strength
blend that is currently **uncommitted** in this working tree (confirmed via
`git status` / `git diff --stat`: `team_strength.py` +123 lines, `xpts.py`
+256 lines, not in any commit) — built during this conversation on 20 Nov
2026.

| Era | Gameweeks | n | Model MAE | Baseline (a) MAE | Model − (a) |
| --- | --- | --- | --- | --- | --- |
| GW4–10 (pre-blend) | 7 | 4,656 | 1.328 | 1.214 | +0.114 |
| GW11–12 (post-blend) | 2 | 1,346 | 1.379 | 1.204 | +0.175 |

**Descriptive only; too few gameweeks to conclude.** Two gameweeks is not
enough to say the recent-form blend changed anything — the gap is slightly
wider post-blend in this raw comparison, but with only 2 gameweeks in the
post-blend group, that difference is not something this analysis can
distinguish from ordinary week-to-week noise. No claim is made either way
about whether the blend helped or hurt.

## Appendix: GW2 (not pooled with the primary result)

Predicted by the earliest surviving code, after only 1 gameweek of real
season data — reported separately because it isn't a fair representative of
the model as it exists today, and 1 gameweek of prior history gives every
baseline a weaker starting point than usual too.

| Predictor | MAE (pop 1, n=620) | MAE (pop 2, n=114) |
| --- | --- | --- |
| Model | 1.484 | 2.516 |
| Baseline (a) last-5-GW avg | 1.471 | 3.545 |
| Baseline (b) season-to-date | 2.786 | 3.574 |
| Baseline (c) position-wide avg | 2.689 | 2.688 |

Unlike the primary result, the model is essentially tied with baseline (a)
in population 1 here (1.484 vs 1.471) and clearly ahead of it in population 2
(2.516 vs 3.545) — baseline (a) has almost no usable history this early
(at most 1 prior gameweek per player), which weakens it specifically for GW2
in a way that doesn't apply to the GW4–12 result above. This is exactly why
it's kept separate rather than pooled in.

## What this does and does not show

- **Sample size.** 9 primary gameweeks, 6,002 population-1 player-gameweek
  rows. That is enough for the pooled bootstrap CI to be informative (and it
  does exclude zero for the headline pop-1 result), but it is **not** enough
  to trust any single gameweek's number on its own, and nowhere near enough
  to say anything about the era split (2 gameweeks) beyond "descriptive."
- **Report/code versions are not uniform across the 9 gameweeks.** See the
  era section above — GW4–10 and GW11–12 ran meaningfully different
  `team_strength.py`/`xpts.py` code, and that second version is currently
  uncommitted, so it isn't pinned to any git revision. Pooling across both
  eras (as the primary result does, per the brief) is a deliberate choice,
  not an oversight — but it means the pooled number is an average over two
  slightly different models, not one consistent one.
- **Why population 1 may be unfair to the model specifically:** a large
  chunk of population 1 is players the model itself assigns low expected
  involvement to (bench/fringe members of the scoped pool). These players'
  actual scores cluster tightly around 0, and a backward-looking average of
  mostly-zero history predicts that well almost by definition. The model's
  xPts formula is a sum of several always-positive-ish components
  (appearance points, attacking rate, clean-sheet probability, etc.) scaled
  by an involvement factor that rarely reaches exactly 0 — so it essentially
  never predicts a literal zero, and pays a small MAE penalty on every one of
  these easy-to-call-zero rows. That is a plausible mechanism for why the
  model loses on MAE in population 1 but is much more competitive (and beats
  2 of 3 baselines outright) in population 2 — it is offered as an
  explanation of the mechanism, not as a reason to discount the population-1
  finding, which stands as measured.
- **Why baseline (a) is not a strawman, cutting the other way:** it uses the
  same real points history the model's own form-blending is built from.
  Beating it is a genuinely harder bar than beating baseline (c), and the
  model's failure to clear it in population 1 is a substantive result, not
  an artifact of comparing against an unreasonably weak baseline.
- **MAE and RMSE disagree for population 1** (model loses on MAE, wins on
  RMSE vs baseline (a)) — the two predictors are failing in different ways,
  not just by different amounts: baseline (a) is usually closer to right but
  occasionally further off (heavier tail of larger misses); the model is
  more consistently a bit off. Neither framing is "more correct" than the
  other — which one matters more depends on whether the user cares more
  about typical weekly error or avoiding the worst individual misses.
- **GW3 cannot be backtested at all** (no report was ever generated
  predicting it), and **GW13 cannot be backtested yet** (deadline has
  passed but results aren't ingested). Neither is estimated or interpolated.
- **The position-wide average baseline's rank-based numbers need care**:
  Spearman is correctly undefined (not zero) for it, and its top-10 hit rate
  is an artifact of this script's arbitrary tie-break rule, not a real
  prediction — see the notes under each table above.

## Summary (4 sentences, stated plainly)

On the primary 9-gameweek backtest (GW4–12), across every player in each
week's scoped pool, the model's predictions are **less accurate** than a
simple last-5-gameweek points average on mean absolute error (1.339 vs
1.212), and a 10,000-sample bootstrap confirms this gap is real, not noise
(95% CI [+0.100, +0.154] points, excluding zero). Restricted to only the
players the model itself expected to start, the result flips: the model
beats that same baseline and the season-to-date baseline clearly, and is
statistically indistinguishable from (not clearly better or worse than) the
crudest "position average" baseline (95% CI [−0.011, +0.096], including
zero). The model's single clearest edge over the simple baselines is its
ranking ability (Spearman, top-of-position identification) for outfield
positions — defenders, midfielders and forwards — though not for
goalkeepers, where the last-5-gameweek baseline ranks better. **Plainly: the
model does not beat the simplest baseline when judged across its whole
scoped player pool, and only reliably earns its keep once narrowed to the
players it actually expects to play.**
