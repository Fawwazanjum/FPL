# Working on this repo

Standing operating rules for this project. These exist because each one was
learned the hard way earlier in the project's life (see commit history /
`memory: fpl-model-project` in Claude's memory for the incidents) — follow
them without being asked again each time.

## Before giving ANY transfer/squad/chip recommendation

1. **Run `python -m fpl_model.run_update`** to get a fresh report from live
   data before answering — don't reason from a stale `reports/latest.json`
   from an earlier session.
2. **Do a full non-PL competition sweep first**, not a reactive check of
   whichever teams happen to already be in the conversation. Use `WebFetch`
   on date/competition-indexed scoreboard pages — one fetch per
   competition/date returns every match, which is what actually scales to
   "all 20 clubs" (team-by-team `WebSearch` does not):
   - `espn.com/soccer/scoreboard/_/league/eng.league_cup/date/YYYYMMDD` — Carabao Cup
   - same pattern for FA Cup, Champions League, Europa League, Conference League
   - check ALL of the above for the current midweek window, not just one competition
   For every squad-relevant player who featured, log minutes/goals/assists/
   xG/xA/defensive actions into `news_overrides.yaml` under
   `midweek_appearances` (schema documented in `news_overrides.example.yaml`).
   Only log what's actually been checked — never guess, never backfill a
   0-minute entry for a game nobody looked at.
3. **Re-run `run_update` after updating news_overrides.yaml** so the
   midweek research actually feeds the numbers, not just informs prose.
4. **Compare players only within their own position.** Never rank a
   defender against a midfielder — use `analysis/value.py`'s
   `xpts_percentile_in_position` / `differential_score` / `template_score`
   / position-filtered `top_differentials` / `top_template_picks`, not raw
   cross-position `xpts_horizon` tables. Exception: whole-squad budget
   allocation (e.g. a wildcard build) is legitimately cross-position, since
   that's a real "where does the next £X go" question — position-relative
   scoring is for "which DEF should I bring in," not "DEF or MID with my
   last £6m."
5. **Any specific factual claim about a player (club, price, injury
   status, minutes)** gets backed by an actual query against the live DB or
   report — never asserted from memory/training data. Training data has a
   cutoff; the live ingest doesn't. If a claim can't be verified right now,
   say so explicitly instead of stating it as fact.
6. **Redeploy the dashboard** (see below) with the fresh report's numbers
   before ending the response.
7. **Never judge opponent quality from `fixtures.team_h_difficulty` /
   `team_a_difficulty`.** That FDR is set by FPL once, before the season
   starts, from squad-cost/reputation heuristics — it does not update for
   actual in-season form, and a team's true attack/defense can be well off
   its preseason billing by GW6+. Use `analysis/team_strength.py`'s
   `attack_index` / `defense_index` instead (shrunk, SOS-adjusted z-scores
   computed from this season's actual goals/xG, refreshed every
   `run_update`) — that's the whole point of that module. For an attacking
   target, look at the opponent's `defense_index` (lower = weaker defense,
   better to attack into); for a clean-sheet/defensive pick, look at the
   opponent's `attack_index` (lower = weaker attack). Caught 2026-10-09:
   assessed a fixture run using the static difficulty column and got a
   materially different (more cautious) read than the real data supported —
   e.g. Man City's defense is only average this season (defense_index
   +0.08) despite the FDR rating a fixture against them a flat "5", and
   Newcastle/Villa's defenses are well below average (-0.48 / -0.43) despite
   a merely "medium" FDR rating. The static column can still be glanced at
   for scheduling context (congestion, which GW a game falls in) — never for
   "is this a good team to target or avoid."
8. **Max 3 players per real-world club in the 15-man squad (`MAX_PER_CLUB`
   in `constants.py`) is a hard FPL rule, not a soft concentration-risk
   preference.** `optimizer/transfer_optimizer.py` already enforces this
   correctly as an ILP constraint, so anything pulled straight from a
   report's `transfer_recommendation` is safe. The gap is in free-text
   conversation: before naming ANY specific player as a target, count how
   many players from that player's club the user already owns — if it's
   already 3, that player is not actually available unless another player
   from the same club is sold in the same move, and that should be said
   explicitly, not framed as a soft "worth knowing" risk. Caught 2026-10-30:
   suggested Gabriel (Arsenal) as a defender option while the user already
   owned 3 Arsenal players (Raya, Konsa, Ødegaard) and only flagged it as a
   "concentration risk" rather than recognizing the move was illegal as
   presented.

## Verifying whether a player actually featured in a match

Two specific, repeated failures (2026-09-17) — both caught by the user, not
self-caught, and both avoidable with a mechanical check rather than "be more
careful":

1. **Seeing a player absent from the starting XI is not the same as
   confirming they didn't play.** Concluded a player was "rested entirely /
   not in the squad" from a starting-lineup list alone, without checking
   the substitutes/bench and in-game substitution events. He'd actually
   come on and played ~20 minutes. **Rule: before stating a player was
   unused or absent from a match, explicitly check the substitutes list
   and any "X came on for Y" reporting — a starting-XI list alone only
   tells you who started, never who ultimately played.** If a source
   doesn't cover substitutions, say the appearance status is unconfirmed
   rather than asserting absence.
2. **A dramatic-sounding injury headline needs a recency check before it's
   repeated, every time.** Surfaced a "player pictured with crutches and a
   protective boot" story in search results and needed a second check to
   discover it was ~3 years stale (a different injury, a different
   competition round, referencing a player who'd left the club by the
   current date). Search results mix eras freely and do not sort by
   relevance-to-now. **Rule: before repeating any injury/news claim,
   cross-check it against something that pins the date — a specific
   season, a competition round that exists in the current calendar, a
   scoreline, or a co-mentioned player/manager who's still actually
   there. If nothing in the result pins it to the current date, say the
   claim is unverified/possibly stale rather than reporting it at face
   value.** This is the same failure mode as the earlier Ampadu/Elanga
   false alarms — it keeps recurring because "look more carefully" isn't
   an actual procedure. The two checks above are.

## The dashboard

Persistent artifact, update in place — do not create a new one:
https://claude.ai/code/artifact/d334b638-3786-4cbd-bec9-42c8a80fa136

Rebuild content from the latest `reports/report_gw*_*.json` (headline chip
call, squad snapshot, transfer hit-vs-bank, position-locked top picks,
midweek intelligence log, data-quality flags) and republish to that same
URL so it stays the one place the user checks each week.

## After a gameweek finishes

Run the backtest against the report that predicted it, to check
calibration rather than just internal consistency:

```
python -m fpl_model.analysis.backtest reports/report_gwN_*.json
```

Grades that report's `xpts_next_gw` predictions against actual results
(bias, MAE, RMSE, overall and by position, plus the biggest individual
misses). Worth a quick look after every gameweek — a real drift in bias or
a position with a consistently bad RMSE is worth investigating before it
compounds across several weeks of recommendations.

## Sense-check squad recommendations before presenting them

Before showing a full rebuilt squad (wildcard/free hit), sanity-check the
total cost against `squad_state.squad_value_tenths + bank_tenths` — this is
now the live-computed real budget (fixed 2026-09-11: it used to pull a
stale cached `manager_history.value` snapshot instead of summing the
already-correctly-computed live sell prices sitting right next to it in the
same function — caught when a user's real FPL site rejected a squad this
tool said was affordable). If a total looks off, it's worth verifying
against what the actual FPL site would show rather than trusting a cached
aggregate field, even one from this codebase's own prior output.

## Known open limitations (don't overclaim these are solved)

- A transferred player's multi-season prior still anchors partly to their
  OLD club's role/minutes pattern for a while after a move — nothing
  currently detects a club change and adjusts prior weighting for it.
- Deep-bench cup-tie appearances (fringe/academy players in an early
  domestic cup round) are the likeliest thing to slip through even a
  systematic sweep — match reports for those are thin to begin with.
- A `status`/`chance_of_playing_override` entry in `news_overrides.yaml`
  has no auto-expiry (unlike `midweek_appearances`, which ages out via
  `MIDWEEK_RELEVANCE_WINDOW_GAMES`) — it's only as fresh as the next person
  remembers to clear it. Caught 2026-10-14: João Pedro's "out" override from
  7 Oct was still active on 14 Oct and made the model predict 0.0 for him
  in GW6; he'd actually recovered and scored 12 points (the gameweek's
  2nd-biggest miss). Before trusting any status override already sitting in
  the file, cross-check it against the player's current live
  `status`/`news`/`chance_of_playing_next_round` — if those have moved on
  (e.g. back to `a`/100%) but the override hasn't been removed, the
  override is stale and should be cleared, not trusted at face value.
