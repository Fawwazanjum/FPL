"""Club-level attack/defense over/underperformance vs their underlying xG.

Sign convention (matches the approved plan):
- attack_overperformance = actual goals scored - team xG. Positive = scoring
  more than their chances deserve (regression risk for their attackers going
  forward). Negative = due a positive correction (buy-low attacking signal).
- defense_overperformance = team xGC - actual goals conceded. Positive = the
  defense is conceding fewer goals than their underlying numbers suggest
  (regression risk — clean sheets may dry up). Negative = defense is
  underperforming and due to tighten up (buy-low defensive signal).
"""

from __future__ import annotations

import sqlite3
import statistics
from dataclasses import dataclass

from fpl_model.config import FormWeights
from fpl_model.storage import repository

# Same purple-patch/blip discipline applied to player minutes/form (see
# rate_blend.py) applied at the team level: a z-score computed from just 1-2
# games is extremely noisy (one big win/loss swings it by several std devs)
# and gets treated by xpts.py as a stable clean-sheet-probability signal if
# left unshrunk. Denominator chosen so index magnitude ramps up gradually
# over a team's first ~8-10 games rather than being taken at face value
# immediately — deliberately conservative, not calibrated against real data.
TEAM_STRENGTH_SHRINKAGE_GAMES = 8
# How much credit/discount a team's attack_index/defense_index gets for the
# average strength of the opponents it's actually faced so far (see memory:
# fpl-model-project) — previously attack_xg/defense_xgc were taken at face
# value regardless of opposition, so a team that happened to open the season
# against three promoted sides looked artificially strong, and one that
# opened against the reigning champions and the two other "big" sides looked
# artificially weak, purely from schedule luck rather than true quality. This
# is a single-pass adjustment (opponents' PRE-adjustment z-scores), not a
# fully converged Massey/Colley-style rating — deliberately: with 1-2 games
# per team early on, chasing convergence would be false precision on top of
# an already-thin sample. Same in-season shrink factor applies to the
# adjusted value as to the raw one, so this doesn't overreact early either.
SOS_SENSITIVITY = 0.4
# How many of a team's most recent FINISHED gameweeks count as "recent form"
# (user request, 2026-11-20: team-level attack/defense ratings should blend
# season-long underlying data with a rolling recent-form window, not just the
# season total — a team can be genuinely hot or cold right now in a way the
# full-season number smooths away). Deliberately simple: an unshrunk z-score
# over whatever games fall in this window (no separate SOS/venue adjustment
# of its own — those nuances already live in the season-long index below,
# and the blend pulls from both).
RECENT_FORM_WINDOW_GAMES = 5


@dataclass
class TeamStrengthResult:
    team_id: int
    games_played: int
    actual_goals_for: int
    actual_goals_against: int
    attack_xg: float
    defense_xgc: float
    attack_overperformance: float
    defense_overperformance: float
    attack_index: float
    defense_index: float
    # Venue-specific strength, sourced from FPL's own strength_attack_home/away
    # and strength_defence_home/away ratings (ingested every run into
    # teams_snapshots but previously unused). Unlike attack_index/defense_index
    # above — which are shrunk z-scores of THIS season's actual xG/goals and so
    # start near-zero in a new season — these are FPL's own curated ratings and
    # carry signal from day one, which is exactly what's missing early on. Kept
    # as separate fields rather than merged into attack_index/defense_index so
    # xpts.py can blend them in with an explicit, tunable weight per fixture
    # (home strength when the team is at home, away strength when it isn't).
    attack_index_home: float = 0.0
    attack_index_away: float = 0.0
    defense_index_home: float = 0.0
    defense_index_away: float = 0.0
    # The SOS_SENSITIVITY-weighted credit/discount already folded into
    # attack_index/defense_index above — kept visible separately so "why did
    # this team's rating move" has a concrete answer (a tough or soft
    # schedule so far), not just an opaque combined number.
    attack_sos_adjustment: float = 0.0
    defense_sos_adjustment: float = 0.0
    # Rolling recent-form indices (RECENT_FORM_WINDOW_GAMES most recent
    # finished gameweeks only, z-scored the same way as the season-long
    # figures above but with no shrinkage/SOS of their own) and the blend of
    # season-long + recent that xpts.py actually scores fixtures with. The
    # season-long attack_index/defense_index above are left untouched (still
    # exactly what they were) so existing callers/tests keep working and the
    # report can show "season" and "recent" side by side, not just one
    # merged number.
    recent_attack_index: float = 0.0
    recent_defense_index: float = 0.0
    recent_games_played: int = 0
    blended_attack_index: float = 0.0
    blended_defense_index: float = 0.0


def _actual_goals_by_team(conn: sqlite3.Connection) -> tuple[dict[int, int], dict[int, int], dict[int, int]]:
    goals_for: dict[int, int] = {}
    goals_against: dict[int, int] = {}
    games_played: dict[int, int] = {}
    for fx in repository.get_finished_fixtures(conn):
        h, a = fx["team_h"], fx["team_a"]
        hs, as_ = fx["team_h_score"] or 0, fx["team_a_score"] or 0
        goals_for[h] = goals_for.get(h, 0) + hs
        goals_against[h] = goals_against.get(h, 0) + as_
        goals_for[a] = goals_for.get(a, 0) + as_
        goals_against[a] = goals_against.get(a, 0) + hs
        games_played[h] = games_played.get(h, 0) + 1
        games_played[a] = games_played.get(a, 0) + 1
    return goals_for, goals_against, games_played


def _attack_xg_and_defense_xgc_by_team(conn: sqlite3.Connection) -> tuple[dict[int, float], dict[int, float]]:
    snapshots = repository.get_latest_player_snapshots(conn)
    attack_xg: dict[int, float] = {}
    best_minutes: dict[int, int] = {}
    defense_xgc: dict[int, float] = {}
    for row in snapshots:
        tid = row["team_id"]
        attack_xg[tid] = attack_xg.get(tid, 0.0) + (row["expected_goals"] or 0.0)
        minutes = row["minutes"] or 0
        if minutes > best_minutes.get(tid, -1):
            best_minutes[tid] = minutes
            defense_xgc[tid] = row["expected_goals_conceded"] or 0.0
    return attack_xg, defense_xgc


def _recent_finished_gameweeks(conn: sqlite3.Connection, window: int) -> list[int]:
    """The most recent `window` gameweek numbers that have at least one
    finished fixture — e.g. with window=5 and GW10 just finished, this is
    [10, 9, 8, 7, 6]. A team missing a fixture inside this window (a
    postponement) simply contributes fewer than `window` games below rather
    than breaking anything."""
    gameweeks = {fx["gameweek"] for fx in repository.get_finished_fixtures(conn)}
    return sorted(gameweeks, reverse=True)[:window]


def _player_team_map(conn: sqlite3.Connection) -> dict[int, int]:
    """player_id -> their CURRENT team_id (latest snapshot). Used to attribute
    player_gw_history rows — which don't carry team_id themselves — to a team
    for the recent-form window below. Same simplification the rest of the
    codebase already makes for a mid-season transfer (see CLAUDE.md's "known
    open limitations"): a transferred player's older rows get attributed to
    their new club, not the one they actually played for at the time."""
    return {row["player_id"]: row["team_id"] for row in repository.get_latest_player_snapshots(conn)}


def _recent_attack_xg_and_defense_xgc_by_team(
    conn: sqlite3.Connection, gameweeks: list[int], player_team: dict[int, int]
) -> tuple[dict[int, float], dict[int, float], dict[int, int]]:
    """Sums each team's attacking xG and (per-fixture, not cumulative)
    defensive xGC across just `gameweeks`, unlike
    _attack_xg_and_defense_xgc_by_team above which uses each player's
    season-cumulative snapshot total. player_gw_history rows are genuinely
    per-gameweek, so — same logic as the season version — attacking xG sums
    across every player on the team that gameweek (an individual, additive
    stat), while defensive xGC takes only the team's most-played-minutes
    player each gameweek (a team-level stat broadcast to every outfield
    player who featured, so summing across players would multiply it by
    however many of them played)."""
    attack_xg: dict[int, float] = {}
    games_played: dict[int, int] = {}
    per_team_gw_defense: dict[tuple[int, int], tuple[float, int]] = {}  # (team,gw) -> (xgc, minutes) of fullest-minutes player so far

    for gw in gameweeks:
        for row in repository.get_player_gw_history_for_gw(conn, gw):
            minutes = row["minutes"] or 0
            if minutes <= 0:
                continue
            tid = player_team.get(row["player_id"])
            if tid is None:
                continue
            attack_xg[tid] = attack_xg.get(tid, 0.0) + (row["expected_goals"] or 0.0)
            key = (tid, gw)
            existing = per_team_gw_defense.get(key)
            if existing is None or minutes > existing[1]:
                per_team_gw_defense[key] = (row["expected_goals_conceded"] or 0.0, minutes)

    defense_xgc: dict[int, float] = {}
    for (tid, _gw), (xgc, _minutes) in per_team_gw_defense.items():
        defense_xgc[tid] = defense_xgc.get(tid, 0.0) + xgc
        games_played[tid] = games_played.get(tid, 0) + 1

    return attack_xg, defense_xgc, games_played


def _zscores(values: dict[int, float]) -> dict[int, float]:
    if not values:
        return {}
    vals = list(values.values())
    mean = statistics.fmean(vals)
    stdev = statistics.pstdev(vals)
    if stdev == 0:
        return {k: 0.0 for k in values}
    return {k: (v - mean) / stdev for k, v in values.items()}


def _venue_strength_by_team(conn: sqlite3.Connection) -> dict[int, sqlite3.Row]:
    return {row["team_id"]: row for row in repository.get_latest_team_snapshots(conn)}


def _opponents_faced_by_team(conn: sqlite3.Connection) -> dict[int, list[int]]:
    opponents: dict[int, list[int]] = {}
    for fx in repository.get_finished_fixtures(conn):
        h, a = fx["team_h"], fx["team_a"]
        opponents.setdefault(h, []).append(a)
        opponents.setdefault(a, []).append(h)
    return opponents


def _strength_of_schedule_adjustment(
    team_ids: list[int], opponents_faced: dict[int, list[int]], opponent_index_raw: dict[int, float]
) -> dict[int, float]:
    """Average PRE-adjustment index of the opponents a team has actually
    faced, for use as a credit/discount term — e.g. average DEFENSE index
    faced feeds the ATTACK adjustment (faced tough defenses and still scored
    well -> more credit than the raw number implies; faced weak defenses ->
    discount), and vice versa for defense against opponents' attack index."""
    adjustment: dict[int, float] = {}
    for tid in team_ids:
        opponents = opponents_faced.get(tid, [])
        if not opponents:
            adjustment[tid] = 0.0
            continue
        adjustment[tid] = statistics.fmean(opponent_index_raw.get(opp, 0.0) for opp in opponents)
    return adjustment


def compute_team_strength(
    conn: sqlite3.Connection, weights: FormWeights | None = None
) -> dict[int, TeamStrengthResult]:
    weights = weights or FormWeights()
    goals_for, goals_against, games_played = _actual_goals_by_team(conn)
    attack_xg, defense_xgc = _attack_xg_and_defense_xgc_by_team(conn)
    team_ids = repository.get_all_team_ids(conn)
    venue_strength = _venue_strength_by_team(conn)

    attack_index_raw = {tid: attack_xg.get(tid, 0.0) for tid in team_ids}
    defense_index_raw = {tid: -defense_xgc.get(tid, 0.0) for tid in team_ids}
    attack_z_live = _zscores(attack_index_raw)
    defense_z_live = _zscores(defense_index_raw)

    # Strength-of-schedule: credit/discount each team's LIVE z-score by the
    # average PRE-adjustment strength of who they've actually played —
    # attack gets adjusted by opponents' defense_z faced, defense by
    # opponents' attack_z faced. See SOS_SENSITIVITY docstring. This is
    # inherently a live-data-only concept (there's no "prior" for a schedule
    # not yet played), so it stays keyed off attack_z_live/defense_z_live,
    # not the blended result below.
    opponents_faced = _opponents_faced_by_team(conn)
    attack_sos = _strength_of_schedule_adjustment(team_ids, opponents_faced, defense_z_live)
    defense_sos = _strength_of_schedule_adjustment(team_ids, opponents_faced, attack_z_live)

    # Recent-form window: same xG/xGC-based z-score approach as the season
    # totals above, but counting only each team's last RECENT_FORM_WINDOW_GAMES
    # finished gameweeks. attack_xg here is a straightforward "higher=better"
    # raw value (z-scored as-is); defense_xgc is negated first so that
    # conceding LESS over the window produces a HIGHER (better) z-score —
    # exactly the same sign convention _zscores already uses for the
    # season-long figures a few lines up.
    recent_gameweeks = _recent_finished_gameweeks(conn, RECENT_FORM_WINDOW_GAMES)
    player_team = _player_team_map(conn)
    recent_attack_xg, recent_defense_xgc, recent_games_played = _recent_attack_xg_and_defense_xgc_by_team(
        conn, recent_gameweeks, player_team
    )
    recent_attack_z = _zscores(recent_attack_xg)
    recent_defense_z = _zscores({tid: -xgc for tid, xgc in recent_defense_xgc.items()})

    # FPL's own home/away ratings, z-scored the same way as the xG-based
    # indices above so they're on a comparable scale to blend against. These
    # need no in-season shrinkage themselves — they're not derived from this
    # season's (thin, early) sample, they're FPL's pre-existing rating.
    attack_home_raw = {tid: (venue_strength[tid]["strength_attack_home"] or 0) for tid in team_ids if tid in venue_strength}
    attack_away_raw = {tid: (venue_strength[tid]["strength_attack_away"] or 0) for tid in team_ids if tid in venue_strength}
    defense_home_raw = {tid: -(venue_strength[tid]["strength_defence_home"] or 0) for tid in team_ids if tid in venue_strength}
    defense_away_raw = {tid: -(venue_strength[tid]["strength_defence_away"] or 0) for tid in team_ids if tid in venue_strength}
    attack_home_z = _zscores(attack_home_raw)
    attack_away_z = _zscores(attack_away_raw)
    defense_home_z = _zscores(defense_home_raw)
    defense_away_z = _zscores(defense_away_raw)

    # BUG FIX (caught by a user's "the model feels reactionary to single-game
    # swings" complaint — see memory: fpl-model-project): attack_index and
    # defense_index previously shrank the live z-score toward a flat neutral
    # ZERO as games_played grew from 0, i.e. every team looked identically
    # average until enough live games accumulated, regardless of actually
    # known quality — Man City rated the same as a newly-promoted side after
    # 1-2 games. Individual PLAYER stats already blend a real multi-season
    # prior (see xpts.py/rate_blend.py); team-level context had none at all.
    # Now shrinks toward FPL's own preseason attack/defense rating (averaged
    # across home/away) instead of toward nothing — early-season ratings
    # stay damped (appropriately cautious about a thin sample) but are
    # anchored to real known team quality instead of a blank slate.
    attack_prior_z = {tid: (attack_home_z.get(tid, 0.0) + attack_away_z.get(tid, 0.0)) / 2 for tid in team_ids}
    defense_prior_z = {tid: (defense_home_z.get(tid, 0.0) + defense_away_z.get(tid, 0.0)) / 2 for tid in team_ids}

    results: dict[int, TeamStrengthResult] = {}
    for tid in team_ids:
        gf = goals_for.get(tid, 0)
        ga = goals_against.get(tid, 0)
        xg = attack_xg.get(tid, 0.0)
        xgc = defense_xgc.get(tid, 0.0)
        n = games_played.get(tid, 0)
        shrink = n / (n + TEAM_STRENGTH_SHRINKAGE_GAMES)
        live_attack = attack_z_live.get(tid, 0.0) + SOS_SENSITIVITY * attack_sos.get(tid, 0.0)
        live_defense = defense_z_live.get(tid, 0.0) + SOS_SENSITIVITY * defense_sos.get(tid, 0.0)
        blended_attack = shrink * live_attack + (1 - shrink) * attack_prior_z.get(tid, 0.0)
        blended_defense = shrink * live_defense + (1 - shrink) * defense_prior_z.get(tid, 0.0)

        # Season-long (blended_attack/blended_defense, i.e. this season's
        # whole-sample attack_index/defense_index) + recent-form window,
        # split per FormWeights.recent_vs_season_split_recent — the SAME
        # config knob already used to blend a PLAYER's recent vs season rate
        # (rate_blend.py), reused here rather than inventing a second,
        # separately-tuned constant for the team-level version of the same
        # idea. A team with 0 games in the recent window (a postponement
        # swallowing its only fixture in that span) just falls back to its
        # recent_z defaulting to 0 (neutral) rather than erroring.
        recent_split = weights.recent_vs_season_split_recent
        recent_attack = recent_attack_z.get(tid, 0.0)
        recent_defense = recent_defense_z.get(tid, 0.0)
        season_plus_recent_attack = (1 - recent_split) * blended_attack + recent_split * recent_attack
        season_plus_recent_defense = (1 - recent_split) * blended_defense + recent_split * recent_defense

        results[tid] = TeamStrengthResult(
            team_id=tid,
            games_played=n,
            actual_goals_for=gf,
            actual_goals_against=ga,
            attack_xg=xg,
            defense_xgc=xgc,
            attack_overperformance=gf - xg,
            defense_overperformance=xgc - ga,
            attack_index=blended_attack,
            defense_index=blended_defense,
            attack_index_home=attack_home_z.get(tid, 0.0),
            attack_index_away=attack_away_z.get(tid, 0.0),
            defense_index_home=defense_home_z.get(tid, 0.0),
            defense_index_away=defense_away_z.get(tid, 0.0),
            attack_sos_adjustment=round(SOS_SENSITIVITY * attack_sos.get(tid, 0.0) * shrink, 3),
            defense_sos_adjustment=round(SOS_SENSITIVITY * defense_sos.get(tid, 0.0) * shrink, 3),
            recent_attack_index=recent_attack,
            recent_defense_index=recent_defense,
            recent_games_played=recent_games_played.get(tid, 0),
            blended_attack_index=season_plus_recent_attack,
            blended_defense_index=season_plus_recent_defense,
        )
    return results
