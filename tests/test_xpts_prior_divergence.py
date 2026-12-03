import pytest

from fpl_model.analysis.team_strength import TeamStrengthResult
from fpl_model.analysis.xpts import compute_player_xpts_gw
from fpl_model.config import FormWeights
from fpl_model.data.scoring_rules import ScoringRules
from fpl_model.storage import repository

TEAM = 1
OPPONENT = 2


def _snap(player_id):
    return {
        "player_id": player_id, "gameweek": 1, "snapshot_date": "2026-08-25T00:00:00",
        "web_name": f"P{player_id}", "team_id": TEAM, "element_type": 2, "now_cost": 50,
        "selected_by_percent": 10.0, "total_points": 10, "event_points": 10, "form": 5.0,
        "points_per_game": 5.0, "bps": 20, "expected_goals": 0.1, "expected_assists": 0.05,
        "expected_goal_involvements": 0.15, "expected_goals_conceded": 1.0, "ict_index": 8.0,
        "influence": 5.0, "creativity": 5.0, "threat": 5.0, "status": "a", "news": None,
        "chance_of_playing_this_round": None, "chance_of_playing_next_round": None,
        "transfers_in_event": 0, "transfers_out_event": 0, "minutes": 90,
    }


def _gw_rows(player_id, minutes_by_gw):
    return [
        {
            "player_id": player_id, "gameweek": gw, "minutes": minutes, "total_points": 5,
            "goals_scored": 0, "assists": 0, "clean_sheets": 0, "goals_conceded": 1, "bonus": 0, "bps": 20,
            "expected_goals": 0.1, "expected_assists": 0.05, "expected_goal_involvements": 0.15,
            "expected_goals_conceded": 1.0, "clearances_blocks_interceptions": 0, "tackles": 0, "recoveries": 0,
            "defensive_contribution": 0, "yellow_cards": 0, "red_cards": 0, "was_home": 1, "opponent_team": OPPONENT,
            "kickoff_time": "2026-08-23T13:00:00Z", "value": 50,
        }
        for gw, minutes in enumerate(minutes_by_gw, start=1)
    ]


def _past_season_row(player_id, season_name, minutes):
    return {
        "player_id": player_id, "season_name": season_name, "total_points": 100, "minutes": minutes,
        "goals_scored": 0, "assists": 2, "clean_sheets": 8, "bps": 300,
        "expected_goals": 1.0, "expected_assists": 2.0, "defensive_contribution": 50, "bonus": 5,
    }


def _fixture(gw):
    return {
        "fixture_id": 1, "gameweek": gw, "kickoff_time": "2026-09-01T13:00:00Z",
        "team_h": TEAM, "team_a": OPPONENT, "team_h_difficulty": 3, "team_a_difficulty": 3,
        "team_h_score": None, "team_a_score": None, "finished": 0,
    }


def _scoring():
    return ScoringRules(
        goals_scored={"GKP": 10, "DEF": 6, "MID": 5, "FWD": 4}, assists=3,
        clean_sheets={"GKP": 4, "DEF": 4, "MID": 1, "FWD": 0}, goals_conceded={"GKP": -1, "DEF": -1, "MID": 0, "FWD": 0},
        defensive_contribution_points={"GKP": 0, "DEF": 2, "MID": 2, "FWD": 2},
        long_play=2, short_play=1, yellow_cards=-1, red_cards=-3,
    )


def _neutral_team_strength():
    ts = TeamStrengthResult(
        team_id=TEAM, games_played=3, actual_goals_for=4, actual_goals_against=4,
        attack_xg=4.0, defense_xgc=4.0, attack_overperformance=0.0, defense_overperformance=0.0,
        attack_index=0.0, defense_index=0.0,
    )
    opp = TeamStrengthResult(
        team_id=OPPONENT, games_played=3, actual_goals_for=4, actual_goals_against=4,
        attack_xg=4.0, defense_xgc=4.0, attack_overperformance=0.0, defense_overperformance=0.0,
        attack_index=0.0, defense_index=0.0,
    )
    return {TEAM: ts, OPPONENT: opp}


def test_stale_high_prior_gets_discounted_toward_this_seasons_reality(conn):
    # Multi-season prior says ~89% minutes share (nailed at their old club);
    # this season (new club) they've only actually had a ~37% share over 3
    # games — a real, sustained gap. p_full_involvement should land below
    # what a naive undiscounted blend would give.
    repository.upsert_player_snapshots(conn, [_snap(1)])
    repository.upsert_player_history_past(conn, [
        _past_season_row(1, "2023/24", minutes=3069),
        _past_season_row(1, "2024/25", minutes=2936),
        _past_season_row(1, "2025/26", minutes=3035),
    ])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [0, 11, 90]))
    repository.upsert_fixtures(conn, [_fixture(4)])

    result = compute_player_xpts_gw(conn, 1, 4, _scoring(), FormWeights(), _neutral_team_strength())

    # Undiscounted blend (w_last=0.625, w_season=0.375 at n=3):
    # 0.625*0.886 + 0.375*0.374 = 0.694
    assert result.p_full_involvement < 0.694


def test_agreeing_prior_and_season_share_is_unaffected(conn):
    # Prior and this-season share both land around the same nailed-on
    # level -> no meaningful gap -> discount shouldn't fire, regression
    # guard so the common case (prior still describes reality) is untouched.
    repository.upsert_player_snapshots(conn, [_snap(1)])
    repository.upsert_player_history_past(conn, [
        _past_season_row(1, "2023/24", minutes=3200),
        _past_season_row(1, "2024/25", minutes=3300),
        _past_season_row(1, "2025/26", minutes=3250),
    ])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [90, 90, 90]))
    repository.upsert_fixtures(conn, [_fixture(4)])

    result = compute_player_xpts_gw(conn, 1, 4, _scoring(), FormWeights(), _neutral_team_strength())
    assert result.p_full_involvement > 0.85


def test_small_early_sample_does_not_trigger_the_discount(conn):
    # Only 2 games played this season -> below PRIOR_DIVERGENCE_MIN_GAMES,
    # even with a big gap -> the sample is too thin to trust over the
    # prior yet, discount must not fire.
    repository.upsert_player_snapshots(conn, [_snap(1)])
    repository.upsert_player_history_past(conn, [_past_season_row(1, "2025/26", minutes=3200)])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [0, 10]))
    repository.upsert_fixtures(conn, [_fixture(3)])

    result = compute_player_xpts_gw(conn, 1, 3, _scoring(), FormWeights(), _neutral_team_strength())
    # If the discount fired despite the thin sample, the prior would get
    # pulled sharply toward the near-zero early season share (~0.06) and
    # land well under 0.5 — asserting comfortably above that distinguishes
    # "discount correctly held off" from "discount incorrectly fired",
    # without pinning a fragile exact blended value.
    assert result.p_full_involvement > 0.65
