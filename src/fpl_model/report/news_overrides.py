"""Loads the manual news-overrides overlay (see news_overrides.example.yaml
for the schema). This file is Claude-maintained — filled in from web-searched
team news before each report run — and is read here purely as data; acquiring
the news itself is explicitly out of scope for this codebase.

Absent file = empty overlay, not an error: this is an optional layer on top
of the FPL API's own status/chance_of_playing fields and the stat-based
role-shift detector, not a requirement for the pipeline to run.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import yaml

log = logging.getLogger(__name__)

VALID_STATUSES = {"out", "doubtful", "available"}
VALID_ROLE_DIRECTIONS = {"more_attacking", "more_defensive"}


@dataclass
class MidweekAppearance:
    """One non-Premier-League appearance (Champions League, Europa, FA Cup,
    Carabao Cup, international) researched manually — FPL's own API only
    covers PL matches, so this is the only way that output reaches the
    model at all. Folded into attacking/DEFCON rate blends with the SAME
    per-90 weighting as a PL game (see memory: fpl-model-project — the
    Rogers/Ødegaard case this was built for: both had strong midweek
    European performances the model was otherwise blind to), not down-
    weighted for being a "lesser" competition.

    Deliberately NOT folded into minutes-reliability/rotation-risk — cup
    lineups get rotated in ways that don't predict Saturday's XI, so a
    cameo (or an unused bench day) here shouldn't move that signal. And
    critically: a player simply having NO entry for a given week must never
    be read as "didn't play" — it means nobody looked, not zero minutes.
    Only log an entry when there's an actual finding to record.

    minutes is required (anchors the per-90 math); goals/assists always
    default to 0 so a quiet appearance can still be logged (minutes-only)
    without accidentally recording a "0 output" data point that drags the
    rate down if the researcher simply didn't check the scoresheet — xg/xa/
    defensive_contribution are left as None when unknown rather than
    guessed at 0, and are then just skipped from that specific rate's blend
    (falling back to actual goals/assists for attacking rate, matching
    _attacking_points_rate_for_season's own PL fallback). No bonus-points
    equivalent exists outside FPL's own BPS system, so these never feed
    bonus_rate.

    gameweek is required too: the PL gameweek this appearance happened
    around (i.e. the one being predicted when it was logged), so xpts.py
    can let it expire after a few gameweeks rather than silently keep
    inflating every future prediction forever. Caught when a GW4 midweek
    entry was still being folded into a GW5+ rate calc over a week later,
    with nothing to age it out (see memory: fpl-model-project) — a one-off
    cup cameo shouldn't carry the same permanent weight as a player's
    actual accumulating season stats.
    """

    minutes: int
    gameweek: int
    competition: str | None = None
    goals: int = 0
    assists: int = 0
    expected_goals: float | None = None
    expected_assists: float | None = None
    defensive_contribution: int | None = None
    note: str | None = None
    source: str | None = None


@dataclass
class NewsOverride:
    player_id: int
    status: str | None = None
    chance_of_playing_override: int | None = None
    role_note: str | None = None
    role_direction: str | None = None
    set_piece_note: str | None = None
    note: str | None = None
    source: str | None = None
    midweek_appearances: list[MidweekAppearance] = field(default_factory=list)


def load_news_overrides(path: Path) -> dict[int, NewsOverride]:
    path = Path(path)
    if not path.exists():
        return {}

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        log.warning("Could not parse news overrides at %s, proceeding without them: %s", path, exc)
        return {}

    players_raw = raw.get("players") or {}
    if not isinstance(players_raw, dict):
        log.warning("news overrides 'players' key is not a mapping, proceeding without them")
        return {}

    overrides: dict[int, NewsOverride] = {}
    for key, data in players_raw.items():
        try:
            player_id = int(key)
        except (TypeError, ValueError):
            log.warning("Skipping news override with non-integer player id: %r", key)
            continue
        if not isinstance(data, dict):
            log.warning("Skipping malformed news override for player %s (not a mapping)", player_id)
            continue

        status = data.get("status")
        if status is not None and status not in VALID_STATUSES:
            log.warning("Skipping invalid status %r for player %s (expected one of %s)", status, player_id, VALID_STATUSES)
            status = None

        role_direction = data.get("role_direction")
        if role_direction is not None and role_direction not in VALID_ROLE_DIRECTIONS:
            log.warning(
                "Skipping invalid role_direction %r for player %s (expected one of %s)",
                role_direction, player_id, VALID_ROLE_DIRECTIONS,
            )
            role_direction = None

        midweek_raw = data.get("midweek_appearances") or []
        if not isinstance(midweek_raw, list):
            log.warning("Skipping midweek_appearances for player %s (not a list)", player_id)
            midweek_raw = []
        midweek_appearances: list[MidweekAppearance] = []
        for entry in midweek_raw:
            if not isinstance(entry, dict) or entry.get("minutes") is None or entry.get("gameweek") is None:
                log.warning(
                    "Skipping malformed midweek_appearances entry for player %s (needs 'minutes' and 'gameweek')",
                    player_id,
                )
                continue
            midweek_appearances.append(
                MidweekAppearance(
                    minutes=int(entry["minutes"]),
                    gameweek=int(entry["gameweek"]),
                    competition=entry.get("competition"),
                    goals=int(entry.get("goals") or 0),
                    assists=int(entry.get("assists") or 0),
                    expected_goals=entry.get("expected_goals"),
                    expected_assists=entry.get("expected_assists"),
                    defensive_contribution=entry.get("defensive_contribution"),
                    note=entry.get("note"),
                    source=entry.get("source"),
                )
            )

        overrides[player_id] = NewsOverride(
            player_id=player_id,
            status=status,
            chance_of_playing_override=data.get("chance_of_playing_override"),
            role_note=data.get("role_note"),
            role_direction=role_direction,
            set_piece_note=data.get("set_piece_note"),
            note=data.get("note"),
            source=data.get("source"),
            midweek_appearances=midweek_appearances,
        )

    return overrides
