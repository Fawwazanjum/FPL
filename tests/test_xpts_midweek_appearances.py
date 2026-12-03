from fpl_model.analysis.team_strength import TeamStrengthResult
from fpl_model.analysis.xpts import compute_player_xpts_gw
from fpl_model.config import FormWeights
from fpl_model.data.scoring_rules import ScoringRules
from fpl_model.report.news_overrides import MidweekAppearance, NewsOverride
from fpl_model.storage import repository

TEAM = 1
OPPONENT = 2


def _snap(player_id, minutes=90):
    return {
        "player_id": player_id, "gameweek": 1, "snapshot_date": "2026-08-25T00:00:00",
        "web_name": f"P{player_id}", "team_id": TEAM, "element_type": 3, "now_cost": 60,
        "selected_by_percent": 10.0, "total_points": 10, "event_points": 10, "form": 5.0,
        "points_per_game": 5.0, "bps": 20, "expected_goals": 0.6, "expected_assists": 0.3,
        "expected_goal_involvements": 0.9, "expected_goals_conceded": 1.0, "ict_index": 8.0,
        "influence": 5.0, "creativity": 5.0, "threat": 5.0, "status": "a", "news": None,
        "chance_of_playing_this_round": None, "chance_of_playing_next_round": None,
        "transfers_in_event": 0, "transfers_out_event": 0, "minutes": minutes,
    }


def _gw_row(player_id, gw, minutes=90):
    return {
        "player_id": player_id, "gameweek": gw, "minutes": minutes, "total_points": 5,
        "goals_scored": 0, "assists": 1, "clean_sheets": 0, "goals_conceded": 1, "bonus": 1, "bps": 20,
        "expected_goals": 0.6, "expected_assists": 0.3, "expected_goal_involvements": 0.9,
        "expected_goals_conceded": 1.0, "clearances_blocks_interceptions": 0, "tackles": 0, "recoveries": 0,
        "defensive_contribution": 0, "yellow_cards": 0, "red_cards": 0, "was_home": 1, "opponent_team": OPPONENT,
        "kickoff_time": "2026-08-23T13:00:00Z", "value": 60,
    }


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


def _setup(conn):
    repository.upsert_player_snapshots(conn, [_snap(1)])
    repository.upsert_player_gw_history(conn, [_gw_row(1, gw) for gw in range(1, 4)])
    repository.upsert_fixtures(conn, [_fixture()])
    return _scoring(), FormWeights(), _neutral_team_strength()


def test_strong_midweek_performance_lifts_attacking_output(conn):
    scoring, weights, team_strength = _setup(conn)
    baseline = compute_player_xpts_gw(conn, 1, 4, scoring, weights, team_strength)

    override = NewsOverride(
        player_id=1,
        midweek_appearances=[
            MidweekAppearance(minutes=90, gameweek=4, competition="Champions League", goals=2, assists=1, note="Man of the match vs Napoli"),
        ],
    )
    boosted = compute_player_xpts_gw(conn, 1, 4, scoring, weights, team_strength, override)
    assert boosted.attacking_pts > baseline.attacking_pts
    assert "MIDWEEK (Champions League)" in boosted.reasoning
    assert "2G 1A" in boosted.reasoning


def test_quiet_unlogged_midweek_game_does_not_penalize_the_player(conn):
    # No midweek_appearances entry at all (e.g. nobody checked, or the game
    # hasn't happened yet) must be identical to the no-override baseline —
    # absence of a logged entry is never read as "played 0 minutes".
    scoring, weights, team_strength = _setup(conn)
    baseline = compute_player_xpts_gw(conn, 1, 4, scoring, weights, team_strength)
    result = compute_player_xpts_gw(conn, 1, 4, scoring, weights, team_strength, NewsOverride(player_id=1))
    assert abs(result.total - baseline.total) < 1e-9


def test_minutes_only_midweek_entry_does_not_drag_down_the_rate(conn):
    # A logged appearance with minutes but no goals/assists (a quiet 90, or
    # simply nobody checked the scoresheet) must not read as "0 output
    # confirmed" any harder than an ordinary quiet PL game would.
    scoring, weights, team_strength = _setup(conn)
    baseline = compute_player_xpts_gw(conn, 1, 4, scoring, weights, team_strength)
    override = NewsOverride(player_id=1, midweek_appearances=[MidweekAppearance(minutes=90, gameweek=4, competition="FA Cup")])
    result = compute_player_xpts_gw(conn, 1, 4, scoring, weights, team_strength, override)
    # Should move only modestly (an extra 0-involvement 90 dilutes the
    # rate a little, same as a real quiet PL game would) rather than
    # collapsing it.
    assert result.attacking_pts > 0
    assert result.attacking_pts <= baseline.attacking_pts


def test_midweek_defensive_contribution_feeds_defcon_when_provided(conn):
    scoring, weights, team_strength = _setup(conn)
    baseline = compute_player_xpts_gw(conn, 1, 4, scoring, weights, team_strength)
    override = NewsOverride(
        player_id=1,
        midweek_appearances=[MidweekAppearance(minutes=90, gameweek=4, competition="Europa League", defensive_contribution=15)],
    )
    result = compute_player_xpts_gw(conn, 1, 4, scoring, weights, team_strength, override)
    assert result.defcon_per90 > baseline.defcon_per90


def test_midweek_entry_without_defensive_contribution_does_not_affect_defcon(conn):
    # DEFCON unknown for this appearance -> excluded from that specific
    # rate, not silently treated as zero defensive actions.
    scoring, weights, team_strength = _setup(conn)
    baseline = compute_player_xpts_gw(conn, 1, 4, scoring, weights, team_strength)
    override = NewsOverride(player_id=1, midweek_appearances=[MidweekAppearance(minutes=90, gameweek=4, goals=1)])
    result = compute_player_xpts_gw(conn, 1, 4, scoring, weights, team_strength, override)
    assert abs(result.defcon_per90 - baseline.defcon_per90) < 1e-9


def test_midweek_appearance_within_the_relevance_window_still_applies(conn):
    # Logged around GW4, predicting GW6 (2 gameweeks later) -> still inside
    # MIDWEEK_RELEVANCE_WINDOW_GAMES, should still lift the rate.
    scoring, weights, team_strength = _setup(conn)
    repository.upsert_player_gw_history(conn, [_gw_row(1, gw) for gw in range(4, 6)])
    repository.upsert_fixtures(conn, [_fixture(gw=6)])
    baseline = compute_player_xpts_gw(conn, 1, 6, scoring, weights, team_strength)
    override = NewsOverride(
        player_id=1,
        midweek_appearances=[MidweekAppearance(minutes=90, gameweek=4, goals=2, assists=1)],
    )
    result = compute_player_xpts_gw(conn, 1, 6, scoring, weights, team_strength, override)
    assert result.attacking_pts > baseline.attacking_pts


def test_midweek_appearance_expires_after_the_relevance_window(conn):
    # The exact bug caught: logged around GW4, still being applied weeks
    # later with nothing to age it out. Predicting GW8 (4 gameweeks later)
    # is well past MIDWEEK_RELEVANCE_WINDOW_GAMES -> must have zero effect,
    # not a permanent standing boost.
    scoring, weights, team_strength = _setup(conn)
    repository.upsert_player_gw_history(conn, [_gw_row(1, gw) for gw in range(4, 8)])
    repository.upsert_fixtures(conn, [_fixture(gw=8)])
    baseline = compute_player_xpts_gw(conn, 1, 8, scoring, weights, team_strength)
    override = NewsOverride(
        player_id=1,
        midweek_appearances=[MidweekAppearance(minutes=90, gameweek=4, goals=2, assists=1)],
    )
    result = compute_player_xpts_gw(conn, 1, 8, scoring, weights, team_strength, override)
    assert abs(result.total - baseline.total) < 1e-9
    assert "MIDWEEK" not in result.reasoning
