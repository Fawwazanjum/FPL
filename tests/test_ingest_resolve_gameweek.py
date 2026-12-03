from fpl_model.data.ingest import resolve_gameweek


def _bootstrap(events):
    return {"events": events}


def _event(id_, finished, is_current=False, is_next=False):
    return {"id": id_, "finished": finished, "is_current": is_current, "is_next": is_next}


def _entry_history(gws):
    return {"current": [{"event": gw} for gw in gws]}


def test_uses_bootstraps_last_finished_event_when_entry_history_agrees():
    bootstrap = _bootstrap([_event(1, True), _event(2, True), _event(3, False, is_current=True)])
    entry_history = _entry_history([1, 2])
    assert resolve_gameweek(bootstrap, entry_history) == 2


def test_prefers_entry_history_when_bootstrap_finished_flag_lags():
    # The exact bug: GW4 genuinely scored (entry-history has it) days after
    # its deadline, but bootstrap still shows finished=False for it.
    bootstrap = _bootstrap([
        _event(1, True), _event(2, True), _event(3, True),
        _event(4, False, is_current=True), _event(5, False, is_next=True),
    ])
    entry_history = _entry_history([1, 2, 3, 4])
    assert resolve_gameweek(bootstrap, entry_history) == 4


def test_falls_back_to_current_event_when_nothing_finished_yet():
    bootstrap = _bootstrap([_event(1, False, is_current=True)])
    entry_history = _entry_history([])
    assert resolve_gameweek(bootstrap, entry_history) == 1


def test_empty_entry_history_does_not_override_bootstrap():
    bootstrap = _bootstrap([_event(1, True), _event(2, False, is_current=True)])
    entry_history = _entry_history([])
    assert resolve_gameweek(bootstrap, entry_history) == 1
