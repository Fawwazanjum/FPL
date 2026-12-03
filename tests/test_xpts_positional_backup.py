from fpl_model.analysis.team_strength import TeamStrengthResult
from fpl_model.analysis.xpts import _positional_backup_boost, compute_player_xpts_gw
from fpl_model.config import FormWeights
from fpl_model.data.scoring_rules import ScoringRules
from fpl_model.storage import repository

DEF = 2
MID = 3
TEAM = 1
OPPONENT = 2


def _snap(player_id, element_type=DEF, chance_of_playing_next_round=None, status="a"):
    return {
        "player_id": player_id, "gameweek": 1, "snapshot_date": "2026-08-25T00:00:00",
        "web_name": f"P{player_id}", "team_id": TEAM, "element_type": element_type, "now_cost": 50,
        "selected_by_percent": 10.0, "total_points": 10, "event_points": 10, "form": 5.0,
        "points_per_game": 5.0, "bps": 20, "expected_goals": 0.2, "expected_assists": 0.1,
        "expected_goal_involvements": 0.3, "expected_goals_conceded": 1.0, "ict_index": 8.0,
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
            "expected_goals": 0.2, "expected_assists": 0.1, "expected_goal_involvements": 0.3,
            "expected_goals_conceded": 1.0, "clearances_blocks_interceptions": 0, "tackles": 0, "recoveries": 0,
            "defensive_contribution": 0, "yellow_cards": 0, "red_cards": 0, "was_home": 1, "opponent_team": OPPONENT,
            "kickoff_time": "2026-08-23T13:00:00Z", "value": 50,
        }
        for gw, minutes in enumerate(minutes_by_gw, start=1)
    ]


def _fixture(gw=4):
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


def test_backup_gets_boosted_when_nailed_positional_teammate_is_doubtful(conn):
    # Player 2 is a nailed DEF starter (90/90/90) now flagged 25% chance of
    # playing. Player 1 is a same-team, same-position backup who's already
    # shown he can play (half-share recent minutes) — he should absorb a
    # meaningful chunk of the vacated minutes, generically, from the news
    # data alone, not by name (see memory: fpl-model-project, the
    # Konsa/Mosquera case that surfaced this gap).
    repository.upsert_player_snapshots(conn, [
        _snap(1, DEF),
        _snap(2, DEF, chance_of_playing_next_round=25, status="d"),
    ])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [0, 45, 90]))
    repository.upsert_player_gw_history(conn, _gw_rows(2, [90, 90, 90]))
    repository.upsert_fixtures(conn, [_fixture()])

    own_recent_share = 0.5  # (0+45+90)/270
    boost = _positional_backup_boost(conn, player_id=1, team_id=TEAM, element_type=DEF, own_recent_share=own_recent_share)
    assert boost > 0.1


def test_already_nailed_player_gets_no_boost_from_a_teammates_doubt(conn):
    # Player 1 is ALSO already at a 100% recent share — no room to absorb
    # more minutes, so a teammate's doubt shouldn't inflate him further.
    repository.upsert_player_snapshots(conn, [
        _snap(1, DEF),
        _snap(2, DEF, chance_of_playing_next_round=25, status="d"),
    ])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [90, 90, 90]))
    repository.upsert_player_gw_history(conn, _gw_rows(2, [90, 90, 90]))
    repository.upsert_fixtures(conn, [_fixture()])

    boost = _positional_backup_boost(conn, player_id=1, team_id=TEAM, element_type=DEF, own_recent_share=1.0)
    assert boost == 0.0


def test_fringe_player_with_no_minutes_gets_no_boost(conn):
    # Player 1 hasn't played at all — no established candidacy, so a
    # teammate's doubt shouldn't hand him a free involvement bump.
    repository.upsert_player_snapshots(conn, [
        _snap(1, DEF),
        _snap(2, DEF, chance_of_playing_next_round=25, status="d"),
    ])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [0, 0, 0]))
    repository.upsert_player_gw_history(conn, _gw_rows(2, [90, 90, 90]))
    repository.upsert_fixtures(conn, [_fixture()])

    boost = _positional_backup_boost(conn, player_id=1, team_id=TEAM, element_type=DEF, own_recent_share=0.0)
    assert boost == 0.0


def test_fully_healthy_positional_group_gives_no_boost(conn):
    # Nobody in the position group has reduced availability -> nothing
    # vacated -> zero boost. Regression guard so a normal week (the common
    # case) isn't perturbed by this mechanism at all.
    repository.upsert_player_snapshots(conn, [
        _snap(1, DEF),
        _snap(2, DEF),
    ])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [0, 45, 90]))
    repository.upsert_player_gw_history(conn, _gw_rows(2, [90, 90, 90]))
    repository.upsert_fixtures(conn, [_fixture()])

    boost = _positional_backup_boost(conn, player_id=1, team_id=TEAM, element_type=DEF, own_recent_share=0.5)
    assert boost == 0.0


def test_a_teammates_doubt_in_a_different_position_has_no_effect(conn):
    # Player 2 plays MID, not DEF — shouldn't influence a DEF's involvement
    # even on the same team, since positions aren't interchangeable slots.
    repository.upsert_player_snapshots(conn, [
        _snap(1, DEF),
        _snap(2, MID, chance_of_playing_next_round=25, status="d"),
    ])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [0, 45, 90]))
    repository.upsert_player_gw_history(conn, _gw_rows(2, [90, 90, 90]))
    repository.upsert_fixtures(conn, [_fixture()])

    boost = _positional_backup_boost(conn, player_id=1, team_id=TEAM, element_type=DEF, own_recent_share=0.5)
    assert boost == 0.0


def test_compute_player_xpts_gw_surfaces_the_boost_in_involvement_and_reasoning(conn):
    scoring, weights = _scoring(), FormWeights()
    team_strength = _neutral_team_strength()
    repository.upsert_player_snapshots(conn, [
        _snap(1, DEF),
        _snap(2, DEF, chance_of_playing_next_round=25, status="d"),
    ])
    repository.upsert_player_gw_history(conn, _gw_rows(1, [0, 45, 90]))
    repository.upsert_player_gw_history(conn, _gw_rows(2, [90, 90, 90]))
    repository.upsert_fixtures(conn, [_fixture()])

    result = compute_player_xpts_gw(conn, 1, 4, scoring, weights, team_strength)
    assert "involvement" in result.reasoning.lower()
    assert "reduced availability" in result.reasoning.lower()
