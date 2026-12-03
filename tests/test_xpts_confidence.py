from fpl_model.analysis.team_strength import TeamStrengthResult
from fpl_model.analysis.xpts import compute_player_xpts_gw
from fpl_model.config import FormWeights
from fpl_model.data.scoring_rules import ScoringRules
from fpl_model.storage import repository

TEAM = 1
OPPONENT = 2


def _snap(player_id, chance_of_playing_next_round=None, status="a"):
    return {
        "player_id": player_id, "gameweek": 1, "snapshot_date": "2026-08-25T00:00:00",
        "web_name": f"P{player_id}", "team_id": TEAM, "element_type": 3, "now_cost": 60,
        "selected_by_percent": 10.0, "total_points": 10, "event_points": 10, "form": 5.0,
        "points_per_game": 5.0, "bps": 20, "expected_goals": 0.3, "expected_assists": 0.1,
        "expected_goal_involvements": 0.4, "expected_goals_conceded": 1.0, "ict_index": 8.0,
        "influence": 5.0, "creativity": 5.0, "threat": 5.0, "status": status, "news": None,
        "chance_of_playing_this_round": chance_of_playing_next_round,
        "chance_of_playing_next_round": chance_of_playing_next_round,
        "transfers_in_event": 0, "transfers_out_event": 0, "minutes": 90,
    }


def _gw_rows(player_id, minutes_by_gw):
    return [
        {
            "player_id": player_id, "gameweek": gw, "minutes": minutes, "total_points": 5,
            "goals_scored": 0, "assists": 0, "clean_sheets": 0, "goals_conceded": 1, "bonus": 0, "bps": 20,
            "expected_goals": 0.3, "expected_assists": 0.1, "expected_goal_involvements": 0.4,
            "expected_goals_conceded": 1.0, "clearances_blocks_interceptions": 0, "tackles": 0, "recoveries": 0,
            "defensive_contribution": 0, "yellow_cards": 0, "red_cards": 0, "was_home": 1, "opponent_team": OPPONENT,
            "kickoff_time": "2026-08-23T13:00:00Z", "value": 60,
        }
        for gw, minutes in enumerate(minutes_by_gw, start=1)
    ]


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


def test_settled_nailed_starter_is_high_confidence(conn):
    repository.upsert_player_snapshots(conn, [_snap(1)])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [90, 88, 90, 90, 90]))
    repository.upsert_fixtures(conn, [_fixture(6)])
    result = compute_player_xpts_gw(conn, 1, 6, _scoring(), FormWeights(), _neutral_team_strength())
    assert result.confidence == "high"


def test_volatile_minutes_is_low_confidence(conn):
    repository.upsert_player_snapshots(conn, [_snap(1)])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [90, 12, 85, 20, 90]))
    repository.upsert_fixtures(conn, [_fixture(6)])
    result = compute_player_xpts_gw(conn, 1, 6, _scoring(), FormWeights(), _neutral_team_strength())
    assert result.confidence == "low"


def test_early_season_thin_sample_is_low_confidence(conn):
    repository.upsert_player_snapshots(conn, [_snap(1)])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [90]))
    repository.upsert_fixtures(conn, [_fixture(2)])
    result = compute_player_xpts_gw(conn, 1, 2, _scoring(), FormWeights(), _neutral_team_strength())
    assert result.confidence == "low"


def test_injury_doubt_is_low_confidence_even_with_settled_minutes(conn):
    repository.upsert_player_snapshots(conn, [_snap(1, chance_of_playing_next_round=50, status="d")])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [90, 90, 90, 90, 90]))
    repository.upsert_fixtures(conn, [_fixture(6)])
    result = compute_player_xpts_gw(conn, 1, 6, _scoring(), FormWeights(), _neutral_team_strength())
    assert result.confidence == "low"


def test_moderate_case_is_medium_confidence(conn):
    # Settled-ish minutes, decent sample, but not quite metronomic enough
    # for "high" -> should land in the middle tier, not get force-rounded
    # to an extreme.
    repository.upsert_player_snapshots(conn, [_snap(1)])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [90, 55, 90, 90, 90]))
    repository.upsert_fixtures(conn, [_fixture(6)])
    result = compute_player_xpts_gw(conn, 1, 6, _scoring(), FormWeights(), _neutral_team_strength())
    assert result.confidence == "medium"
