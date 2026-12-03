from fpl_model.analysis.squad_state import compute_free_transfers, compute_squad_state
from fpl_model.config import AppConfig
from fpl_model.storage import repository


def gw_row(gameweek, event_transfers=0):
    return {"gameweek": gameweek, "event_transfers": event_transfers}


def test_baseline_one_free_transfer_entering_gw2():
    history = [gw_row(1)]
    assert compute_free_transfers(history, [], upcoming_gw=2) == 1


def test_unused_transfer_rolls_over():
    history = [gw_row(1), gw_row(2, event_transfers=0)]
    assert compute_free_transfers(history, [], upcoming_gw=3) == 2


def test_used_transfer_does_not_roll_over():
    history = [gw_row(1), gw_row(2, event_transfers=1)]
    assert compute_free_transfers(history, [], upcoming_gw=3) == 1


def test_hit_does_not_go_negative():
    history = [gw_row(1), gw_row(2, event_transfers=3)]
    assert compute_free_transfers(history, [], upcoming_gw=3) == 1


def test_wildcard_gameweek_does_not_consume_bank():
    # A wildcard/free-hit gameweek leaves the FT count frozen — "not
    # affected" per FPL's own rule, not just spared the usual subtraction.
    # Previously this asserted 2 (the old, buggy behavior that still applied
    # a +1 rollover on a chip gameweek); caught when a user's real FT count
    # (1) diverged from what this tool reported (2) after a Free Hit.
    history = [gw_row(1), gw_row(2, event_transfers=8)]
    chips = [{"chip_name": "wildcard", "event": 2}]
    assert compute_free_transfers(history, chips, upcoming_gw=3) == 1


def test_real_world_case_transfer_then_free_hit_gives_one_not_two():
    # The exact sequence that exposed the bug: GW2 used the 1 banked
    # transfer (1 -> 0 -> rolls to 1 entering GW3), GW3 played Free Hit
    # (frozen at 1, no bonus rollover) -> should enter GW4 with 1 FT, not 2.
    history = [gw_row(1), gw_row(2, event_transfers=1), gw_row(3, event_transfers=0)]
    chips = [{"chip_name": "freehit", "event": 3}]
    assert compute_free_transfers(history, chips, upcoming_gw=4) == 1


def test_free_transfers_cap_at_five():
    history = [gw_row(1)] + [gw_row(gw, event_transfers=0) for gw in range(2, 10)]
    assert compute_free_transfers(history, [], upcoming_gw=10) == 5


# --- compute_squad_state: Free Hit reversion ---------------------------------
# Free Hit's picks are a one-gameweek-only virtual team that reverts to the
# real squad immediately after. A user hit exactly this: after playing Free
# Hit in GW3, the tool handed back the Free Hit team as "current_squad" for
# GW4 planning — a squad that no longer existed. See memory: fpl-model-project.

TEAM_ID = 555


def _pick_row(gw, player_id, is_captain=False, on_bench=False):
    return {
        "team_id": TEAM_ID, "gameweek": gw, "player_id": player_id,
        "squad_position": 1, "multiplier": 0 if on_bench else (2 if is_captain else 1),
        "is_captain": 1 if is_captain else 0, "is_vice_captain": 0,
    }


def _history_row(gw, **overrides):
    row = {
        "team_id": TEAM_ID, "gameweek": gw, "points": 50, "total_points": 50 * gw,
        "rank": 1, "overall_rank": 1, "bank": 0, "value": 1000,
        "event_transfers": 0, "event_transfers_cost": 0, "points_on_bench": 0,
    }
    row.update(overrides)
    return row


def _minimal_config(**overrides):
    return AppConfig(team_id=TEAM_ID, **overrides)


def test_free_hit_gameweek_sources_squad_from_the_prior_real_gameweek(conn):
    # Real squad locked for GW2: players 1 and 2.
    repository.upsert_manager_picks(conn, [_pick_row(2, 1), _pick_row(2, 2, is_captain=True)])
    # GW3 is a Free Hit — a completely different (temporary) team.
    repository.upsert_manager_picks(conn, [_pick_row(3, 99), _pick_row(3, 98, is_captain=True)])
    repository.upsert_manager_history(conn, [_history_row(1), _history_row(2), _history_row(3)])
    repository.upsert_chips_used(conn, [{"team_id": TEAM_ID, "chip_name": "freehit", "event": 3}])

    state = compute_squad_state(conn, _minimal_config())

    assert state.gameweek == 3  # scoring/fixture timeline is still GW3 -> upcoming GW4
    assert set(state.current_squad) == {1, 2}  # NOT {98, 99}, the Free Hit team
    assert state.captain_id == 2
    assert any("Free Hit" in f for f in state.data_quality_flags)


def test_no_free_hit_uses_the_last_gameweek_directly(conn):
    repository.upsert_manager_picks(conn, [_pick_row(2, 1), _pick_row(2, 2, is_captain=True)])
    repository.upsert_manager_history(conn, [_history_row(1), _history_row(2)])

    state = compute_squad_state(conn, _minimal_config())

    assert set(state.current_squad) == {1, 2}
    assert not any("Free Hit" in f for f in state.data_quality_flags)


def _gw_history_row_with_value(player_id, gw, value):
    return {
        "player_id": player_id, "gameweek": gw, "minutes": 90, "total_points": 2,
        "goals_scored": 0, "assists": 0, "clean_sheets": 0, "goals_conceded": 0, "bonus": 0, "bps": 0,
        "expected_goals": 0.0, "expected_assists": 0.0, "expected_goal_involvements": 0.0,
        "expected_goals_conceded": 0.0, "clearances_blocks_interceptions": 0, "tackles": 0, "recoveries": 0,
        "defensive_contribution": 0, "yellow_cards": 0, "red_cards": 0, "was_home": 1, "opponent_team": 2,
        "kickoff_time": "2026-08-23T13:00:00Z", "value": value,
    }


def _player_snapshot_with_cost(player_id, now_cost):
    return {
        "player_id": player_id, "gameweek": 2, "snapshot_date": "2026-09-01T00:00:00",
        "web_name": f"P{player_id}", "team_id": 1, "element_type": 3, "now_cost": now_cost,
        "selected_by_percent": 5.0, "total_points": 10, "event_points": 2, "form": 3.0,
        "points_per_game": 3.0, "bps": 10, "expected_goals": 0.0, "expected_assists": 0.0,
        "expected_goal_involvements": 0.0, "expected_goals_conceded": 0.0, "ict_index": 5.0,
        "influence": 1.0, "creativity": 1.0, "threat": 1.0, "status": "a", "news": None,
        "chance_of_playing_this_round": None, "chance_of_playing_next_round": None,
        "transfers_in_event": 0, "transfers_out_event": 0, "minutes": 90,
    }


def test_squad_value_uses_live_sell_prices_not_the_stale_cached_history_value(conn):
    # The exact bug a user caught: their real FPL wildcard rejected a squad
    # this tool said was affordable, by precisely the gap this closes.
    # manager_history's 'value' field is a point-in-time snapshot that can
    # drift stale after ordinary market-wide price movement; the live sell
    # price (purchase price + 50% of any since-bought profit, per FPL's
    # real rule) was already being computed correctly elsewhere and just
    # never used for the reported total. Player bought at £5.0m, now costs
    # £7.0m -> true sell price is £5.0m + 50% of £2.0m profit = £6.0m.
    repository.upsert_manager_picks(conn, [_pick_row(2, 1, is_captain=True)])
    repository.upsert_manager_history(conn, [_history_row(1), _history_row(2, value=9999)])
    repository.upsert_player_gw_history(conn, [_gw_history_row_with_value(1, 1, value=50)])
    repository.upsert_player_snapshots(conn, [_player_snapshot_with_cost(1, now_cost=70)])

    state = compute_squad_state(conn, _minimal_config())

    assert state.squad_value_tenths == 60  # true live sell price, not the stale 9999 cached value
    assert state.sell_prices[1] == 60


def test_free_hit_walks_back_past_a_second_free_hit(conn):
    # Edge case: Free Hit used in both GW3 and GW5 — GW5's squad state should
    # walk back to GW4 (the real squad), not GW3 (also a Free Hit team).
    repository.upsert_manager_picks(conn, [
        _pick_row(2, 1),
        _pick_row(3, 91),  # GW3 free hit team
        _pick_row(4, 1),  # real squad restored, unchanged from GW2 in this test
        _pick_row(5, 92),  # GW5 free hit team
    ])
    repository.upsert_manager_history(conn, [_history_row(g) for g in range(1, 6)])
    repository.upsert_chips_used(conn, [
        {"team_id": TEAM_ID, "chip_name": "freehit", "event": 3},
        {"team_id": TEAM_ID, "chip_name": "freehit", "event": 5},
    ])

    state = compute_squad_state(conn, _minimal_config())

    assert state.gameweek == 5
    assert set(state.current_squad) == {1}
