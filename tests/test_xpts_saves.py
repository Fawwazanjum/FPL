from fpl_model.analysis.xpts import _save_rate_per90
from fpl_model.config import FormWeights
from fpl_model.storage import repository

WEIGHTS = FormWeights()


def _gw_row(player_id, gw, minutes, saves):
    return {
        "player_id": player_id, "gameweek": gw, "minutes": minutes, "total_points": 2,
        "goals_scored": 0, "assists": 0, "clean_sheets": 0, "goals_conceded": 1,
        "bonus": 0, "bps": 10, "expected_goals": 0.0, "expected_assists": 0.0,
        "expected_goal_involvements": 0.0, "expected_goals_conceded": 1.0,
        "clearances_blocks_interceptions": 0, "tackles": 0, "recoveries": 0,
        "defensive_contribution": 0, "yellow_cards": 0, "red_cards": 0,
        "was_home": 1, "opponent_team": 2, "kickoff_time": "2026-08-23T13:00:00Z", "value": 50,
        "saves": saves,
    }


def test_no_games_gives_zero_rate(conn):
    rate = _save_rate_per90(conn, 1, WEIGHTS, 0)
    assert rate == 0.0


def test_a_busy_keeper_shows_a_real_positive_rate(conn):
    # 4 full games, 4 saves each -> 4.0 saves/90 at face value; shrunk toward
    # the zero prior at this sample size (same purple-patch discipline as
    # bonus/attacking rate), but should still land clearly above zero.
    rows = [_gw_row(1, gw, 90, saves=4) for gw in range(1, 5)]
    repository.upsert_player_gw_history(conn, rows)
    rate = _save_rate_per90(conn, 1, WEIGHTS, 4)
    assert 0.0 < rate < 4.0


def test_unused_rows_dont_dilute_the_rate(conn):
    # An unused bench keeper (0 minutes, 0 saves by construction) mixed in
    # with real starts shouldn't drag the per-90 rate down -- only played
    # rows should count, same as bonus_rate_per90. n (team games) is held
    # equal across both so this isolates the rate-averaging behavior, not
    # blend_rate's separate (and already-tested elsewhere) n-dependent
    # weighting.
    rows = [_gw_row(1, gw, 90, saves=6) for gw in range(1, 4)] + [_gw_row(1, 4, 0, saves=0)]
    repository.upsert_player_gw_history(conn, rows)
    rate_with_unused = _save_rate_per90(conn, 1, WEIGHTS, 4)

    rows2 = [_gw_row(2, gw, 90, saves=6) for gw in range(1, 5)]
    repository.upsert_player_gw_history(conn, rows2)
    rate_all_played = _save_rate_per90(conn, 2, WEIGHTS, 4)

    assert abs(rate_with_unused - rate_all_played) < 1e-9


def test_two_keepers_compare_directly_on_the_raw_rate(conn):
    busy = [_gw_row(1, gw, 90, saves=6) for gw in range(1, 7)]
    quiet = [_gw_row(2, gw, 90, saves=1) for gw in range(1, 7)]
    repository.upsert_player_gw_history(conn, busy)
    repository.upsert_player_gw_history(conn, quiet)
    busy_rate = _save_rate_per90(conn, 1, WEIGHTS, 6)
    quiet_rate = _save_rate_per90(conn, 2, WEIGHTS, 6)
    assert busy_rate > quiet_rate
