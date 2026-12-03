# Why did decisions differ from the raw model, and does it change the verdict?

Read-only, extends `analysis/overrides/REPORT.md` without editing it — this
file **corrects two specific interval claims** made there (flagged explicitly
below) rather than silently leaving them standing. New code:
`step3_evidence.py`, `step4_classify_and_summarize.py`. New data:
`step3_evidence.json`, `step3_evidence_readable.txt`, `step4_summary.json`.

## Method, stated plainly

For every gameweek in GW4–12 where the lineup, captain, or transfer decision
differed from the raw model, three things were checked, and **only these**:

1. **Report-generation-to-deadline margin** — reused directly from
   `analysis/validation/step2_selected_reports.json` (the real FPL deadline,
   fetched live, vs. the selected report's generation time).
2. **Every report generated for that same predicted gameweek** (not just the
   one selected for comparison) — compared the earliest to the selected one
   for each player involved in the divergence, looking specifically at
   `news_overrides_applied` and the `reasoning` text in `xpts_by_player`.
3. **The current `news_overrides.yaml`'s own dated notes** for those players.

**What this cannot see, stated up front:** `news_overrides.yaml` is
git-ignored and has never been committed — `git log` returns nothing for it,
confirmed directly. There is no way to reconstruct what it said at any past
moment except through what survives inside each historical report's own
`news_overrides_applied` snapshot. And even the *selected* report for a
gameweek still leaves a gap — the margin in the table below — between its
generation and the actual deadline that no later report checks. A real,
unlogged development in that window would be invisible to this method. This
is why the classification below leans on "cannot tell" rather than assuming
silence means nothing happened, and why "judgement" below means specifically
*nothing is recorded* that explains the divergence, not that nothing real
occurred.

## Report-to-deadline margins, every gameweek with a divergence

Every single gameweek in GW4–12 had at least one divergence (lineup, captain,
or transfer) — there is no gameweek in the primary window where the actual
decision matched the model on all three fronts.

| GW | Selected report → real deadline | Margin |
| --- | --- | --- |
| 2 (appendix) | 2026-08-28 17:00 UTC → 17:30 UTC | 29 min |
| 4 | 2026-09-12 08:51 UTC → 12:30 UTC | 219 min (3.6 hr) |
| 5 | 2026-09-17 09:54 UTC → 2026-09-18 17:30 UTC | 1896 min (31.6 hr) |
| 6 | 2026-10-09 12:57 UTC → 2026-10-10 10:00 UTC | 1263 min (21.0 hr) |
| 7 | 2026-10-14 12:49 UTC → 2026-10-17 10:00 UTC | 4150 min (69.2 hr) |
| 8 | 2026-10-23 15:25 UTC → 17:30 UTC | 125 min (2.1 hr) |
| 9 | 2026-10-30 14:40 UTC → 2026-10-31 11:00 UTC | 1220 min (20.3 hr) |
| 10 | 2026-11-05 22:20 UTC → 2026-11-06 18:30 UTC | 1210 min (20.2 hr) |
| 11 | 2026-11-20 19:56 UTC → 2026-11-21 11:00 UTC | 904 min (15.1 hr) |
| 12 | 2026-11-27 17:04 UTC → 18:30 UTC | 86 min (1.4 hr) |

GW7's margin (69 hours) is the largest, and both reports available for that
gameweek were generated the same day — the biggest unmonitored gap in the
dataset. Flagged specifically on that gameweek's entries below.

## Classification of every divergence

**"News" (a)** = a specific, dated change in recorded information between
report generations that plausibly explains the direction of the divergence.
**"Judgement" (b)** = checked, and nothing recorded distinguishes the
relevant players — includes cases where the actual decision went *against*
the grain of recorded news (a deliberate contrarian call, not a blind spot).
**"Cannot tell" (c)** = the record itself is ambiguous.

| GW | Event | Model | Actual | Pts diff (actual−model) | Class | Why |
| --- | --- | --- | --- | --- | --- | --- |
| 2 (appendix) | Transfer | 4-player hit (Collins, Lacroix, O'Shea, Guéhi in) | 1 swap (Lewis-Potter in) | −31 (next 5) | **(a) News** | 3 of the model's 4 sell targets gained news *against* selling them between report generations; the actual target gained news *against* keeping him. See below. |
| 4 | Lineup XI | Ampadu | Konsa | −1 | (b) Judgement | Konsa's rotation doubt was already cleared in the compared report |
| 4 | Captain | B.Fernandes | Rogers | +12 | **(c) Cannot tell** | B.Fernandes's set-piece note vanished between reports for unclear reasons |
| 5 | Lineup XI | De Cuyper | Konsa | −5 | (b) Judgement | No news on either player |
| 5 | Captain | B.Fernandes | Haaland | +8 | (b) Judgement | No news on either player |
| 5 | Transfer | Hit: sell João Pedro+Elanga | No transfer (kept both) | −16 (next 5) | (b) Judgement | João Pedro's injury news was *already in the compared report* — kept him *against* that news, not because of unknown news |
| 6 | Lineup XI | Davis+Ampadu | Konsa+João Pedro | +14 | (b) Judgement | João Pedro's own override said GW6 was "likely too soon" — started him anyway, against the record, and he returned 12 |
| 6 | Transfer | Bank: Mbeumo+Isidor in | King in | −3 (next 5) | (b) Judgement | No news on King/Mbeumo/Isidor |
| 7 | Lineup XI | Davis+Cherki | Konsa+King | +11 | (b) Judgement | No news found; only 2 same-day reports exist, ~3 days before deadline — largest blind-spot gameweek |
| 7 | Transfer | Bank: Groß+Tarkowski in | Cherki+Mbeumo in | −6 (next 5) | (b) Judgement | Same blind-spot caveat as above |
| 8 | Lineup XI | João Pedro | King | +6 | (b) Judgement | João Pedro's note confirms full recovery in both available reports |
| 8 | Transfer | Bank: Tavernier in | No transfer | −11 (next 5) | (b) Judgement | No news on Tavernier |
| 9 | Lineup XI | Ødegaard | Rogers | +6 | (b) Judgement | No status/role news for either |
| 9 | Transfer | Tavernier+Isak in | Van Hecke+Isak in | −4 (next 5) | (b) Judgement | João Pedro's new thigh injury (appeared between these two reports) explains why *both sides* sell him — that's agreement, not the divergence; the actual point of difference (Tavernier vs Van Hecke) has no news either way |
| 10 | Captain | Haaland | Isak | +12 | (b) Judgement | No news; matches the conversation record of an explicit form-based argument |
| 11 | Captain | Isak | Haaland | −6 | (b) Judgement | No news across 5 reports spanning 11 days |
| 12 | Lineup XI | Ødegaard | Mbeumo | 0 | (b) Judgement | Mbeumo's note is word-for-word identical in both reports |

**GW4's wildcard is still excluded from the transfer comparison** (per
`REPORT.md`'s Step 1 finding — a full rebuild has no single-transfer
counterfactual), so it contributes no transfer row here either.

## Points difference, (a) vs (b) — the direct answer to the question asked

**Primary window (GW4–12): zero events classified as (a) News.** Every
single divergence in the primary analysis is either (b) Judgement or (c)
Cannot tell — there is no gameweek in GW4–12 where a recorded piece of news
explains why the actual decision departed from the raw model.

| Category | n events | Points (actual − model) |
| --- | --- | --- |
| (a) News | 0 | — |
| (b) Judgement | 15 | **+5** |
| (c) Cannot tell | 1 | +12 (not attributable either way) |

By type, within (b) Judgement only:
- Lineup XI swaps: 7 events, **+31**
- Captaincy (2×actual-points convention, as in `REPORT.md`): 3 events, **+14**
- Transfers (next-5 window): 5 events, **−40**

**The one (a) News event in the whole dataset is in the GW2 appendix, and it
favours the raw model by −31 points** — the model's rejected 4-transfer hit
would have scored 48 points net of its hit cost vs. 17 for the actual single
swap, and this is the one case with direct, dated evidence (news appearing
on 3 of the model's 4 proposed sales, and on the actual target) of what
information was actually available when. Kept in the appendix per the
existing GW2 convention, not pooled into the primary totals above.

**Reconciling with `REPORT.md`'s original totals:** the original lineup
total (+44) and captaincy total (+26) were computed as whole-gameweek
quantities that don't decompose cleanly against the XI-only and
captain-only (2× convention) numbers here — that non-additivity is explained
in `REPORT.md` and isn't a new problem; this table simply reports each event
on its own terms, split by classification, rather than reopening that
convention.

## Gameweek-level intervals, redone — two corrections to `REPORT.md`

All three intervals below are computed over **events** (one value per
divergent gameweek, per decision type), not player-rows, as instructed.

### Lineup XI only (7 events: GW4, 5, 6, 7, 8, 9, 12)

Diffs: −1, −5, +14, +11, +6, +6, 0. Sign test: 4 favour actual, 2 favour
model, 1 tied — p = 0.6875 (no signal). **Bootstrap 95% CI on the mean:
[−0.14, +9.00] — now INCLUDES zero.**

**This corrects `REPORT.md`'s Step 2 finding.** The original lineup bootstrap
(CI [+1.44, +8.44], excluding zero) was computed over 9 whole-gameweek
values that mixed XI-selection diffs together with captaincy diffs in
gameweeks where both differed. Isolating the XI-only events (a cleaner,
non-overlapping unit — exactly what "redo at gameweek level" asks for) no
longer excludes zero. The original claim that the lineup process was
"unlikely to be pure noise" does not hold up once XI and captaincy are kept
separate; treat it as retracted.

### Captaincy only (4 events: GW4, 5, 10, 11)

Diffs: +12, +8, +12, −6. Sign test: 3 favour actual, 1 favours model,
p = 0.625. Bootstrap 95% CI: [−1.50, +12.00] — **includes zero**, same
conclusion as `REPORT.md` originally reported (not distinguishable from
noise), unchanged by this correction.

### Transfers, next-5 window (5 events: GW5, 6, 7, 8, 9) — bootstrap dropped

Diffs: −16, −3, −6, −11, −4. **No bootstrap CI is reported here.** The 5
divergent gameweeks' next-5 windows overlap heavily in which real
result-gameweeks they sum — GW5's window is GW6–10, GW6's is GW7–11, GW7's
is GW8–12, GW8's is GW9–12, GW9's is GW10–12. Every pair of these windows
shares at least 2 real gameweeks of underlying results, so the 5 values are
not independent draws, and a bootstrap resample across them would overstate
precision. **This replaces `REPORT.md`'s transfer bootstrap CI** ([−12.6,
−4.0]), which should be treated as not statistically justified for the same
reason, even though it happened to point the same direction as the plain
counts below.

**What stands without a CI:** all 5 of 5 divergent gameweeks favour the
model's recommendation over the actual decision (0 better, 5 worse). Sign
test: p = 0.0625 — short of the conventional 0.05 threshold, but a clean
sweep across every available instance. This plain count, not an interval,
is the right way to state this finding.

## Summary (4 sentences, accurate whichever way it goes)

Not one of the 16 lineup, captain, or transfer decisions that departed from
the raw model in the primary GW4–12 window can be attributed to news that
arrived after the report was generated — every single one is either a
judgement call with nothing new on record, or genuinely unclear from what
was kept. The one clear, well-evidenced case of real news explaining a
divergence sits in the excluded GW2 appendix, and it favoured the *model's*
rejected recommendation by 31 points, not the actual decision. Once lineup
and captaincy are measured as their own, non-overlapping events rather than
blended whole-gameweek numbers, the previously-reported "lineup beats the
model" interval no longer excludes zero and should be treated as
unconfirmed; the transfer finding survives this redo as a plain count (5 of
5 divergences favoured the model) but without a defensible confidence
interval, because the 5-gameweek windows being compared are not independent
of each other. Taken together, this doesn't rescue the raw model's case on
lineup/captaincy, but it does make the earlier claim that the review step
"clearly" outperformed there weaker than first reported.
