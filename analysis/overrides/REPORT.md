# Did the review step (Claude + the user, together) beat the raw model?

Read-only analysis. No existing model code, config, database tables, or
reports were modified; nothing was committed. All scripts and outputs live
under `analysis/overrides/`: `step1_inspect.py`, `step2_5_compare.py`,
`lineup_results.json`, `transfer_results.json`, `summary.json`,
`player_names.json`. Uses the exact same 9 primary gameweeks (GW4–12) and the
same deadline-based report selection as `analysis/validation/` — not
recomputed, reused directly from `step2_selected_reports.json`.

**Framing, as requested:** "the raw model" below means the saved report's own
output (its stored `transfer_recommendation`, and its lineup optimiser
re-run on whatever squad was actually owned — see Step 1). "My decision" /
"actual" means what was actually played on the real FPL account — i.e.
whatever came out of the full review process (Claude's analysis plus the
user's own judgement and final call) together. Every number below is
measuring **that combined review-and-decide step against the raw model**,
not the user in isolation.

## Step 1 — what exists, checked before computing anything

Everything needed is stored; nothing required for this analysis is missing.
Two things are worth flagging before the numbers, because they change how
some comparisons had to be built:

1. **The report's own stored squad usually isn't the squad actually played
   that gameweek.** For 7 of the 9 primary gameweeks (all except GW5 and
   GW8), a transfer was made between when the report was generated and the
   real deadline, so the report's `current_lineup`/`transfer_recommendation`
   reflect a squad slightly different from the one that actually took the
   field. **Fix used:** for the lineup/captaincy comparison (Steps 2–3), the
   model's recommendation was recomputed by calling the existing, unmodified
   `lineup_optimizer.solve()` function directly on the squad actually owned
   that gameweek (from `manager_picks`), using that same report's own
   `xpts_next_gw` numbers — every actually-owned player was confirmed
   present in the relevant report's scored pool first, so this recomputation
   never had to guess a missing number.
2. **GW4 was a wildcard** (`chips_used`: `wildcard` @ event 4) — a full
   squad rebuild, not a single transfer. The report's stored squad for that
   week and the actual post-wildcard squad share only 4 of 15 players. GW4 is
   therefore **excluded from the Step 4 transfer-recommendation comparison**
   (there is no single "recommended transfer" to compare against a full
   rebuild) but is **included normally** in the lineup/captaincy comparison,
   since that only needs the actual 15 owned players, which is unambiguous
   regardless of how the squad got there. No other chip was used in GW4–12.

## Step 2 — lineup: the model's XI/captain for my actual squad vs what I played

Both scored on real `player_gw_history` points, captain doubled, no
auto-substitutions, on the exact same 15 players (what was actually owned
that week) in both cases — only the choice of which 11 to start and who to
captain differs.

| GW | Model pts | Actual pts | Diff (actual − model) | Captain differs? |
| --- | --- | --- | --- | --- |
| 4 | 81 | 86 | **+5** | yes |
| 5 | 52 | 51 | **−1** | yes |
| 6 | 46 | 60 | **+14** | no |
| 7 | 62 | 73 | **+11** | no |
| 8 | 51 | 57 | **+6** | no |
| 9 | 61 | 67 | **+6** | no |
| 10 | 70 | 76 | **+6** | yes |
| 11 | 51 | 48 | **−3** | yes |
| 12 | 49 | 49 | **0** | no |

**Cumulative: actual beat the model's lineup choice by +44 points over 9
gameweeks** (6 gameweeks better, 2 worse, 1 equal). Sign test on the 8
non-equal gameweeks: 6 favour actual vs 2 favour the model, **p = 0.289 —
not significant** (direction alone isn't a reliable signal from this few
gameweeks). Bootstrap 95% CI on the mean per-gameweek diff (10,000
resamples): **[+1.44, +8.44], excluding zero** — but this interval is driven
by two large single-gameweek swings (GW6 +14, GW7 +11, both from benching
Ampadu/Davis who returned 0–1 that week), not a consistent small weekly
edge. These two statistics disagree on purpose: the sign test says "not
enough consistency to trust," the bootstrap says "the sizes involved make
pure noise unlikely" — both are true at once, and with 9 gameweeks neither
should be read as a confident verdict.

**Every player-level disagreement, and who was right:**

| GW | Model started, I benched (pts) | I started, model benched (pts) |
| --- | --- | --- |
| 4 | Ampadu (7) | Konsa (6) — model's pick scored more here |
| 5 | De Cuyper (6) | Konsa (1) — model's pick scored more here |
| 6 | Davis (1), Ampadu (1) | Konsa (4), João Pedro (12) — my picks scored more here |
| 7 | Davis (0), Cherki (0) | Konsa (9), King (2) — my picks scored more here |
| 8 | João Pedro (0) | King (6) — my pick scored more here |
| 9 | Ødegaard (3) | Rogers (9) — my pick scored more here |
| 12 | Ødegaard (1) | Mbeumo (1) — tied |

(GW10, GW11 had no XI disagreement — only the captain differed, see below.)

## Step 3 — captaincy, plus the "highest-owned player" baseline

| GW | Model's captain (pts×2) | My captain (pts×2) | Highest-owned baseline (pts×2, ownership) |
| --- | --- | --- | --- |
| 4 | B.Fernandes (4) | Rogers (16) | João Pedro (24, 74.5%) |
| 5 | B.Fernandes (4) | Haaland (12) | Haaland (12, 74.0%) |
| 6 | B.Fernandes (2) | B.Fernandes (2) | Haaland (12, 75.2%) |
| 7 | Haaland (26) | Haaland (26) | Haaland (26, 77.3%) |
| 8 | Haaland (16) | Haaland (16) | Haaland (16, 78.5%) |
| 9 | Haaland (4) | Haaland (4) | Haaland (4, 79.1%) |
| 10 | Haaland (4) | Isak (16) | Haaland (4, 78.8%) |
| 11 | Isak (10) | Haaland (4) | Haaland (4, 74.8%) |
| 12 | Isak (4) | Isak (4) | Haaland (18, 75.7%) |
| **Total** | **74** | **100** | **120** |

My captaincy choices beat the raw model's by +26 over the 9 gameweeks (3
better, 1 worse, 5 tied; sign test on the 4 non-tied weeks: p = 0.625, not
significant; bootstrap 95% CI [−0.67, +6.67], **includes zero** — this one
genuinely is indistinguishable from noise, unlike the lineup result above).

**The dumb "always captain the most-owned player" baseline beats both** —
120 points, +20 ahead of my actual choices and +46 ahead of the raw model.
This is worth saying plainly: over this sample, simply captaining Haaland
(who was the single most-owned player in 8 of these 9 gameweeks) would have
outscored both the review process and the model it's being measured against.
With only 9 gameweeks this is a descriptive fact, not a statistically
confident rule — but it's a real, unflattering data point for both sides of
this comparison, not just the model.

## Step 4 — transfers

Compared player-vs-player: each path's "forward" player(s) (what it bought,
or whoever it kept if it made no move while the other side did), scored over
real results for the next 1 and next 5 gameweeks, each path paying its own
actual hit cost. GW4 excluded (wildcard, see Step 1). GW10–12 are omitted
from the table below because **the actual decision matched the model's
recommendation exactly** in all three — no divergence to score.

| GW | Model recommended | What I actually did | Next-1 diff (actual − model) | Next-5 diff (actual − model) |
| --- | --- | --- | --- | --- |
| 5 | Hit (−4): Mykolenko, Mbeumo in / João Pedro, Elanga out | No transfer (kept João Pedro, Elanga) | +6 | **−16** |
| 6 | Bank: Mbeumo, Isidor in / João Pedro, Elanga out | King in / Elanga out | −6 | **−3** |
| 7 | Bank: Groß, Tarkowski in / Rogers, Mykolenko out | Cherki, Mbeumo in / B.Fernandes, Ampadu out | 0 | **−6** |
| 8 | Bank: Tavernier in / King out | No transfer (kept King) | −1 | **−11** |
| 9 | Bank: Tavernier, Isak in / Rogers, João Pedro out | Van Hecke, Isak in / Mykolenko, João Pedro out | +1 | **−4** |

**Next-1 gameweek: a wash** — 2 better, 2 worse, 1 tied, cumulative diff = 0,
sign test p = 1.0 (no signal at all over just the immediate week). **Next-5
gameweeks: the actual decision scored fewer points than the model's
recommendation in every single one of the 5 disagreements** (0 better, 5
worse), cumulative **−40 points** over 5 gameweeks of divergence. Sign test
p = 0.0625 (just short of conventional significance, but a 5-for-5 sweep is
a real pattern, not nothing) — bootstrap 95% CI on the mean 5-week diff:
**[−12.6, −4.0], excluding zero**. **Stated directly: on this sample,
whenever the actual decision departed from the raw model's transfer
recommendation, the model's choice would have scored more points five
gameweeks later every time.**

## Step 5 — cumulative summary

| Dimension | Actual − model (cumulative, primary GW4–12) | Verdict |
| --- | --- | --- |
| Lineup (XI + captain choice, same squad) | **+44** | Actual ahead; bootstrap excludes zero, sign test does not — read with care |
| Captaincy alone | **+26** | Actual ahead; both bootstrap and sign test say not distinguishable from noise |
| Transfers, next 5 gameweeks (5 divergent GWs only) | **−40** | **Model ahead, consistently (5/5), bootstrap excludes zero** |

The three dimensions point in different directions. The review process added
real value in choosing which already-owned players to start and captain, but
on this sample it subtracted value specifically in deciding which players to
buy and sell — and did so consistently, not just on average.

## What this does and does not show

- **Sample size is small everywhere in this report** — 9 gameweeks total, 8
  non-equal lineup gameweeks, 4 non-tied captaincy gameweeks, and only 5
  actual transfer disagreements. Every confidence interval above should be
  read as wide and provisional; this analysis is not statistical proof of a
  persistent pattern in either direction, just what happened in these 9
  weeks.
- **Report/code versions are not uniform**, exactly as flagged in
  `analysis/validation/REPORT.md`: GW4–10 used the code committed through 11
  Sep 2026, GW11–12 used the currently-uncommitted season+recent-form blend
  built on 20 Nov 2026. Any "the model" comparison above is really an
  average over two slightly different models.
- **Luck is not separated from skill anywhere in this report.** A single
  booking, a last-minute lineup change, or one big haul can flip a
  gameweek's lineup/captaincy diff entirely (e.g. GW6/GW7's large lineup
  swings came from specific bench players returning near-zero). None of
  these numbers claim the better-scoring choice was the better-reasoned one
  in the moment, only that it scored more.
- **The review step is Claude and the user together, not either alone** —
  this report cannot and does not separate "the user overruling Claude" from
  "Claude recommending something different from the raw report" from "both
  agreeing to deviate." All of it is bundled into "actual," by design, per
  the framing requested.
- **Selection effects:** GW4 is excluded from the transfer comparison (not
  just set aside like GW2) because a wildcard genuinely has no single-
  transfer counterfactual to compare against — this is a real exclusion, not
  a cosmetic one, and it removes the single largest squad-change decision in
  the whole window from Step 4 specifically (it is still included in Steps
  2–3). GW10–12 are also excluded from the transfer table specifically
  because they show *agreement*, not disagreement — the headline −40 is
  only computed over the weeks where a real choice was actually made
  differently, which is the right population to answer "was departing from
  the model's advice a good idea," but means the Step 4 number says nothing
  about the (more common) weeks where the recommendation was simply followed.
- **The transfer methodology is player-vs-player, not whole-squad.** It
  compares the specific player each path bought (or kept, if no transfer was
  made) over the following real gameweeks — it does not simulate a full
  alternative 15-man squad's lineup and captaincy choices for 5 future
  weeks, because doing so would require inventing additional model/human
  decisions that never actually happened. This is a deliberate simplification
  stated plainly, not an attempt to hide it.
- **GW2 is excluded from every primary number** (reported fully in the
  appendix below) for the same reason as `analysis/validation`: it was
  predicted by the earliest surviving code after only one gameweek of data.

## Appendix: GW2 (not pooled with the primary result)

- **Lineup/captaincy:** not separately re-run for this appendix (the primary
  report's methodology already covers GW4–12; GW2 is included here only for
  the transfer comparison below, to match `analysis/validation`'s appendix
  treatment).
- **Transfers:** the model recommended an aggressive 4-player hit (−12):
  Collins, Lacroix, O'Shea, Guéhi in for Jacquet, James, Mosquera, Pedro
  Porro out. I actually made one simple transfer instead: Lewis-Potter in
  for Mac Allister, no hit.
  - Next 1 gameweek: tied (both 2 points after cost).
  - **Next 5 gameweeks: the model's rejected 4-transfer hit would have
    scored 48 points net of its −12 hit cost, vs 17 points for the actual
    single swap — a 31-point gap in the model's favour.** This is a striking
    result precisely in the gameweek being excluded from the primary
    analysis as unrepresentative (earliest code, thinnest candidate pool at
    the time) — included here for completeness, not pooled into any
    headline number.

## Summary (4 sentences, accurate whichever way the result went)

The review process clearly improved on the raw model's **lineup and
captaincy** choices for the same 15 owned players (+44 and +26 points over 9
gameweeks respectively), though only the lineup gap is large enough that a
bootstrap resample doesn't comfortably call it noise, and a stricter
direction-only test does not confirm either one. The raw model's **transfer
recommendations beat the actual decision every single time they were
departed from** (5 out of 5 divergent gameweeks, −40 points cumulative over
the following 5 real gameweeks), which is the one place in this report where
following the model more closely would plausibly have scored more. A third,
even simpler baseline — always captaining the most-owned player — beat both
the raw model and the actual decisions on captaincy alone over this sample,
which should temper confidence in either side's captaincy judgement. With
only 9 gameweeks and several of the differences not statistically
distinguishable from noise, the honest overall read is: the review step
earned its keep on starting XI and captain selection, but on this evidence
would have done better deferring to the raw model specifically on transfers.
