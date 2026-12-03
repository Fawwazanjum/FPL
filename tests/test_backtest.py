import json

import pytest

from fpl_model.analysis.backtest import run_backtest
from fpl_model.storage import repository


def _gw_row(player_id, gameweek, total_points, minutes=90):
    return {
        "player_id": player_id, "gameweek": gameweek, "minutes": minutes, "total_points": total_points,
        "goals_scored": 0, "assists": 0, "clean_sheets": 0, "goals_conceded": 0, "bonus": 0, "bps": 0,
        "expected_goals": 0.0, "expected_assists": 0.0, "expected_goal_involvements": 0.0,
        "expected_goals_conceded": 0.0, "clearances_blocks_interceptions": 0, "tackles": 0, "recoveries": 0,
        "defensive_contribution": 0, "yellow_cards": 0, "red_cards": 0, "was_home": 1, "opponent_team": 2,
        "kickoff_time": "2026-08-23T13:00:00Z", "value": 50,
    }


def _write_report(tmp_path, predictions, upcoming_gw=2):
    report = {
        "metadata": {"generated_at": "2026-08-28T18:01:02", "gameweek": upcoming_gw - 1, "upcoming_gameweek": upcoming_gw},
        "analysis": {"xpts_by_player": predictions},
    }
    path = tmp_path / "report_test.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return path


def test_computes_error_and_aggregate_stats(conn, tmp_path):
    repository.upsert_player_gw_history(conn, [
        _gw_row(1, 2, total_points=8),
        _gw_row(2, 2, total_points=2),
    ])
    predictions = {
        "1": {"web_name": "A", "position": "MID", "xpts_next_gw": 6.0},
        "2": {"web_name": "B", "position": "DEF", "xpts_next_gw": 4.0},
    }
    report_path = _write_report(tmp_path, predictions)

    result = run_backtest(conn, report_path)

    assert result.gameweek == 2
    assert result.n_players == 2
    row_a = next(r for r in result.rows if r.player_id == 1)
    assert row_a.error == pytest.approx(2.0)  # 8 actual - 6 predicted
    row_b = next(r for r in result.rows if r.player_id == 2)
    assert row_b.error == pytest.approx(-2.0)  # 2 actual - 4 predicted
    assert result.mean_error == pytest.approx(0.0)  # errors cancel out
    assert result.mean_absolute_error == pytest.approx(2.0)


def test_breaks_down_by_position(conn, tmp_path):
    repository.upsert_player_gw_history(conn, [
        _gw_row(1, 2, total_points=10),
        _gw_row(2, 2, total_points=10),
        _gw_row(3, 2, total_points=1),
    ])
    predictions = {
        "1": {"web_name": "A", "position": "FWD", "xpts_next_gw": 5.0},
        "2": {"web_name": "B", "position": "FWD", "xpts_next_gw": 5.0},
        "3": {"web_name": "C", "position": "DEF", "xpts_next_gw": 1.0},
    }
    report_path = _write_report(tmp_path, predictions)

    result = run_backtest(conn, report_path)

    assert result.by_position["FWD"].n_players == 2
    assert result.by_position["FWD"].mean_error == pytest.approx(5.0)
    assert result.by_position["DEF"].n_players == 1
    assert result.by_position["DEF"].mean_error == pytest.approx(0.0)


def test_player_with_no_actual_result_is_excluded_not_scored_as_zero(conn, tmp_path):
    # Player 2 had no fixture that gameweek (blank gameweek, or simply
    # wasn't ingested) -> must be excluded, not treated as "scored 0".
    repository.upsert_player_gw_history(conn, [_gw_row(1, 2, total_points=6)])
    predictions = {
        "1": {"web_name": "A", "position": "MID", "xpts_next_gw": 5.0},
        "2": {"web_name": "B", "position": "MID", "xpts_next_gw": 5.0},
    }
    report_path = _write_report(tmp_path, predictions)

    result = run_backtest(conn, report_path)

    assert result.n_players == 1
    assert {r.player_id for r in result.rows} == {1}


def test_no_overlap_raises_rather_than_silently_returning_empty(conn, tmp_path):
    predictions = {"1": {"web_name": "A", "position": "MID", "xpts_next_gw": 5.0}}
    report_path = _write_report(tmp_path, predictions, upcoming_gw=99)

    with pytest.raises(ValueError, match="No overlap"):
        run_backtest(conn, report_path)


def test_biggest_over_and_under_predictions_are_ranked(conn, tmp_path):
    repository.upsert_player_gw_history(conn, [
        _gw_row(1, 2, total_points=20),  # big underprediction: actual >> predicted
        _gw_row(2, 2, total_points=0),   # big overprediction: predicted >> actual
    ])
    predictions = {
        "1": {"web_name": "Hero", "position": "FWD", "xpts_next_gw": 4.0},
        "2": {"web_name": "Bust", "position": "FWD", "xpts_next_gw": 8.0},
    }
    report_path = _write_report(tmp_path, predictions)

    result = run_backtest(conn, report_path)

    assert result.biggest_underpredictions[0].web_name == "Hero"
    assert result.biggest_overpredictions[0].web_name == "Bust"
