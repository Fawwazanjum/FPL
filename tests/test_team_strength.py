from fpl_model.analysis.team_strength import RECENT_FORM_WINDOW_GAMES, compute_team_strength
from fpl_model.config import FormWeights
from fpl_model.storage import repository


def _team_snapshot(team_id, name, attack_home=1000, attack_away=1000, defence_home=1000, defence_away=1000):
    return {
        "team_id": team_id, "gameweek": 1, "name": name, "short_name": name[:3].upper(),
        "strength_overall_home": 1000, "strength_overall_away": 1000,
        "strength_attack_home": attack_home, "strength_attack_away": attack_away,
        "strength_defence_home": defence_home, "strength_defence_away": defence_away,
        "snapshot_date": "2026-08-25T00:00:00",
    }


def _player_snapshot(player_id, team_id, minutes, expected_goals, expected_goals_conceded):
    return {
        "player_id": player_id, "gameweek": 1, "snapshot_date": "2026-08-25T00:00:00",
        "web_name": f"P{player_id}", "team_id": team_id, "element_type": 4,
        "now_cost": 50, "selected_by_percent": 5.0, "total_points": 3, "event_points": 3,
        "form": 3.0, "points_per_game": 3.0, "bps": 10, "expected_goals": expected_goals,
        "expected_assists": 0.0, "expected_goal_involvements": expected_goals,
        "expected_goals_conceded": expected_goals_conceded, "ict_index": 5.0,
        "influence": 1.0, "creativity": 1.0, "threat": 1.0, "status": "a", "news": None,
        "chance_of_playing_this_round": None, "chance_of_playing_next_round": None,
        "transfers_in_event": 0, "transfers_out_event": 0, "minutes": minutes,
    }


def _fixture(fixture_id, gw, team_h, team_a, h_score, a_score):
    return {
        "fixture_id": fixture_id, "gameweek": gw, "kickoff_time": "2026-08-23T13:00:00Z",
        "team_h": team_h, "team_a": team_a, "team_h_difficulty": 3, "team_a_difficulty": 3,
        "team_h_score": h_score, "team_a_score": a_score, "finished": 1,
    }


def _gw_history_row(player_id, gw, expected_goals, expected_goals_conceded, minutes=90):
    return {
        "player_id": player_id, "gameweek": gw, "minutes": minutes, "total_points": 2,
        "goals_scored": 0, "assists": 0, "clean_sheets": 0, "goals_conceded": 1, "bonus": 0, "bps": 10,
        "expected_goals": expected_goals, "expected_assists": 0.0, "expected_goal_involvements": expected_goals,
        "expected_goals_conceded": expected_goals_conceded, "clearances_blocks_interceptions": 0,
        "tackles": 0, "recoveries": 0, "defensive_contribution": 0, "yellow_cards": 0, "red_cards": 0,
        "was_home": 1, "opponent_team": 99, "kickoff_time": "2026-08-23T13:00:00Z", "value": 50,
    }


def test_attack_overperformance_positive_when_scoring_more_than_xg(conn):
    repository.upsert_team_snapshots(conn, [_team_snapshot(1, "TeamA"), _team_snapshot(2, "TeamB")])
    # TeamA's players generated 1.0 xG combined but the team actually scored 3
    repository.upsert_player_snapshots(conn, [_player_snapshot(101, 1, 90, 1.0, 1.0), _player_snapshot(201, 2, 90, 1.0, 1.0)])
    repository.upsert_fixtures(conn, [_fixture(1, 1, 1, 2, 3, 0)])

    result = compute_team_strength(conn)
    assert result[1].attack_overperformance == 3 - 1.0
    assert result[1].actual_goals_for == 3


def test_defense_overperformance_positive_when_conceding_fewer_than_xgc(conn):
    repository.upsert_team_snapshots(conn, [_team_snapshot(1, "TeamA"), _team_snapshot(2, "TeamB")])
    # TeamA's defense "should" have conceded 2.5 xGC but actually conceded 0
    repository.upsert_player_snapshots(conn, [_player_snapshot(101, 1, 90, 0.0, 2.5), _player_snapshot(201, 2, 90, 0.0, 1.0)])
    repository.upsert_fixtures(conn, [_fixture(1, 1, 1, 2, 3, 0)])

    result = compute_team_strength(conn)
    assert result[1].defense_overperformance == 2.5 - 0
    assert result[1].actual_goals_against == 0


def test_attack_index_ranks_higher_xg_team_above_lower(conn):
    repository.upsert_team_snapshots(conn, [_team_snapshot(1, "Strong"), _team_snapshot(2, "Weak")])
    repository.upsert_player_snapshots(conn, [_player_snapshot(101, 1, 90, 3.0, 1.0), _player_snapshot(201, 2, 90, 0.2, 1.0)])
    repository.upsert_fixtures(conn, [_fixture(1, 1, 1, 2, 1, 1)])

    result = compute_team_strength(conn)
    assert result[1].attack_index > result[2].attack_index


def test_single_game_index_is_heavily_shrunk_toward_neutral(conn):
    # One extreme early-season performance (huge xG gap after 1 game) should NOT
    # produce a near-full-magnitude z-score — this is the bug that let one wild
    # GW1 result badly distort clean-sheet-probability/xPts for many gameweeks.
    repository.upsert_team_snapshots(conn, [_team_snapshot(1, "Strong"), _team_snapshot(2, "Weak")])
    repository.upsert_player_snapshots(conn, [_player_snapshot(101, 1, 90, 5.0, 1.0), _player_snapshot(201, 2, 90, 0.1, 1.0)])
    repository.upsert_fixtures(conn, [_fixture(1, 1, 1, 2, 1, 1)])

    result = compute_team_strength(conn)
    assert result[1].games_played == 1
    raw_z = 1.0  # symmetric 2-team z-score is always +/-1
    expected_shrunk = raw_z * (1 / (1 + 8))
    assert abs(result[1].attack_index - expected_shrunk) < 1e-9
    assert abs(result[1].attack_index) < 0.2  # heavily damped, not near +/-1


def test_more_games_played_trusts_the_index_more(conn):
    repository.upsert_team_snapshots(conn, [_team_snapshot(1, "Strong"), _team_snapshot(2, "Weak")])
    repository.upsert_player_snapshots(conn, [_player_snapshot(101, 1, 90, 5.0, 1.0), _player_snapshot(201, 2, 90, 0.1, 1.0)])
    # 8 finished fixtures between the same two teams -> games_played=8 each
    repository.upsert_fixtures(conn, [_fixture(i, i, 1, 2, 1, 1) for i in range(1, 9)])

    result = compute_team_strength(conn)
    assert result[1].games_played == 8
    assert abs(result[1].attack_index - 0.5) < 1e-9  # shrink = 8/(8+8) = 0.5


def test_zero_games_played_uses_fpl_preseason_rating_not_flat_neutral(conn):
    # The actual bug a user caught: before this fix, ANY team with no games
    # played yet rated identically neutral (attack_index ~0) regardless of
    # being Man-City-tier or newly-promoted-tier — team context was pure
    # single-season noise dampened toward nothing, not toward known quality.
    # With 0 games played, shrink=0, so attack_index should now equal the
    # FPL preseason rating exactly (no live signal exists yet to blend in).
    repository.upsert_team_snapshots(conn, [
        _team_snapshot(1, "Elite", attack_home=1400, attack_away=1400),
        _team_snapshot(2, "Newlypromoted", attack_home=900, attack_away=900),
    ])
    # No fixtures, no player_snapshots -> games_played=0 for both.

    result = compute_team_strength(conn)

    assert result[1].games_played == 0
    assert result[2].games_played == 0
    assert result[1].attack_index > 0.5  # clearly above neutral
    assert result[2].attack_index < -0.5  # clearly below neutral
    assert result[1].attack_index > result[2].attack_index


def test_strength_of_schedule_discounts_attack_after_facing_weak_defense(conn):
    # Team A's attack faced only WeakDef (high xGC). StrongDef is a separate
    # team purely to give the league-wide defense z-score something to spread
    # over — it never plays A.
    repository.upsert_team_snapshots(
        conn, [_team_snapshot(1, "A"), _team_snapshot(2, "WeakDef"), _team_snapshot(3, "StrongDef")]
    )
    repository.upsert_player_snapshots(conn, [
        _player_snapshot(101, 1, 90, 1.5, 1.0),
        _player_snapshot(201, 2, 90, 1.0, 3.0),  # weak defense: high xGC
        _player_snapshot(301, 3, 90, 1.0, 0.2),  # strong defense: low xGC
    ])
    repository.upsert_fixtures(conn, [
        _fixture(1, 1, 1, 2, 2, 1),  # A vs WeakDef
        _fixture(2, 1, 2, 3, 1, 1),  # WeakDef vs StrongDef — doesn't involve A
    ])

    result = compute_team_strength(conn)
    assert result[1].attack_sos_adjustment < 0


def test_strength_of_schedule_credits_attack_after_facing_strong_defense(conn):
    # Same shape as above, but A's only fixture is against the STRONG defense
    # this time — the sign of the adjustment should flip.
    repository.upsert_team_snapshots(
        conn, [_team_snapshot(1, "A"), _team_snapshot(2, "WeakDef"), _team_snapshot(3, "StrongDef")]
    )
    repository.upsert_player_snapshots(conn, [
        _player_snapshot(101, 1, 90, 1.5, 1.0),
        _player_snapshot(201, 2, 90, 1.0, 3.0),
        _player_snapshot(301, 3, 90, 1.0, 0.2),
    ])
    repository.upsert_fixtures(conn, [
        _fixture(1, 1, 1, 3, 1, 1),  # A vs StrongDef
        _fixture(2, 1, 2, 3, 1, 1),  # WeakDef vs StrongDef — doesn't involve A
    ])

    result = compute_team_strength(conn)
    assert result[1].attack_sos_adjustment > 0


def test_strength_of_schedule_credits_defense_after_facing_strong_attack(conn):
    # Team A's defense faced only StrongAtt (high xG). WeakAtt is a separate
    # team purely to give the attack z-score spread to work with.
    repository.upsert_team_snapshots(
        conn, [_team_snapshot(1, "A"), _team_snapshot(2, "StrongAtt"), _team_snapshot(3, "WeakAtt")]
    )
    repository.upsert_player_snapshots(conn, [
        _player_snapshot(101, 1, 90, 1.0, 1.0),
        _player_snapshot(201, 2, 90, 3.0, 1.0),  # strong attack: high xG
        _player_snapshot(301, 3, 90, 0.2, 1.0),  # weak attack: low xG
    ])
    repository.upsert_fixtures(conn, [
        _fixture(1, 1, 1, 2, 1, 1),  # A vs StrongAtt
        _fixture(2, 1, 2, 3, 1, 1),  # StrongAtt vs WeakAtt — doesn't involve A
    ])

    result = compute_team_strength(conn)
    assert result[1].defense_sos_adjustment > 0


def _setup_recent_form_divergence_scenario(conn):
    """Team A (id 1) and Team B (id 2) have IDENTICAL season-long totals (12.0
    xG each, over the same 10 games) but opposite recent-5 patterns: A was
    cold for its first 5 games then red-hot for its last 5; B was the exact
    mirror image (hot then cold). Team C (id 3) is just there to give the
    z-scores something to spread over. Every team gets exactly one fixture
    per gameweek (against an unregistered "dummy" opponent, so it doesn't
    pollute A/B/C's own z-scores) across GW1-10, so games_played and the
    recent-5-gameweek window line up cleanly: GW6-10 is "recent", GW1-5 is
    the earlier part of the season that only shows up in the season-long
    total."""
    repository.upsert_team_snapshots(conn, [
        _team_snapshot(1, "A"), _team_snapshot(2, "B"), _team_snapshot(3, "C"),
    ])
    fixtures = []
    gw_history = []
    fixture_id = 1
    for gw in range(1, 11):
        a_xg = 2.0 if gw > 5 else 0.4  # cold (GW1-5) then hot (GW6-10)
        b_xg = 0.4 if gw > 5 else 2.0  # hot (GW1-5) then cold (GW6-10) — mirror image
        c_xg = 0.6
        gw_history.append(_gw_history_row(101, gw, a_xg, 1.0))
        gw_history.append(_gw_history_row(201, gw, b_xg, 1.0))
        gw_history.append(_gw_history_row(301, gw, c_xg, 1.0))
        fixtures.append(_fixture(fixture_id, gw, 1, 10, 1, 1)); fixture_id += 1
        fixtures.append(_fixture(fixture_id, gw, 2, 11, 1, 1)); fixture_id += 1
        fixtures.append(_fixture(fixture_id, gw, 3, 12, 1, 1)); fixture_id += 1
    repository.upsert_player_gw_history(conn, gw_history)
    repository.upsert_fixtures(conn, fixtures)
    # Season-cumulative snapshot = sum of the 10 per-game values above:
    # A = 5*0.4 + 5*2.0 = 12.0, B = 5*2.0 + 5*0.4 = 12.0 (same total as A),
    # C = 10*0.6 = 6.0.
    repository.upsert_player_snapshots(conn, [
        _player_snapshot(101, 1, 90, 12.0, 10.0),
        _player_snapshot(201, 2, 90, 12.0, 10.0),
        _player_snapshot(301, 3, 90, 6.0, 10.0),
    ])


def test_recent_form_window_only_counts_last_five_gameweeks(conn):
    _setup_recent_form_divergence_scenario(conn)
    result = compute_team_strength(conn)
    assert result[1].games_played == 10  # season-long: all 10 games counted
    assert result[1].recent_games_played == RECENT_FORM_WINDOW_GAMES == 5


def test_blended_index_differentiates_teams_that_season_long_index_cannot(conn):
    # The whole point of this feature: two teams can have an IDENTICAL
    # season-long attack_index (same total output, same games played) while
    # being in completely different current form — the season-only number
    # is blind to that, the blended one isn't.
    _setup_recent_form_divergence_scenario(conn)
    result = compute_team_strength(conn)

    # Season-long totals were engineered to be identical for A and B.
    assert abs(result[1].attack_index - result[2].attack_index) < 1e-9

    # A was on fire in its last 5 games, B went cold — recent_attack_index
    # must reflect that even though the season total doesn't.
    assert result[1].recent_attack_index > result[2].recent_attack_index

    # And the blended index actually used by xpts.py must inherit that
    # recent-form gap, not collapse back to the identical season-only value.
    assert result[1].blended_attack_index > result[2].blended_attack_index


def test_recent_form_weight_is_configurable_via_form_weights(conn):
    # Setting the recent-vs-season split to 0 should make the blended index
    # collapse exactly onto the season-only index — proving the split is
    # actually wired through from FormWeights, not a hardcoded constant.
    _setup_recent_form_divergence_scenario(conn)
    result = compute_team_strength(conn, FormWeights(recent_vs_season_split_recent=0.0))
    assert abs(result[1].blended_attack_index - result[1].attack_index) < 1e-9
    assert abs(result[2].blended_attack_index - result[2].attack_index) < 1e-9

    # And setting it to 1 should make the blended index collapse exactly
    # onto the recent-only index.
    result_full_recent = compute_team_strength(conn, FormWeights(recent_vs_season_split_recent=1.0))
    assert abs(result_full_recent[1].blended_attack_index - result_full_recent[1].recent_attack_index) < 1e-9
