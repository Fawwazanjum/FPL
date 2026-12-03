"""Pydantic Report contract. Claude reads the written JSON to build the dashboard
artifact — this schema is the interface between the Python model and the agent.

Phase 1 only populates ReportMetadata + SquadAssessment. Later phases (form,
xpts, transfer/lineup/chip recommendations, differentials) extend this file
additively — existing fields are not renamed or removed once other code and
Claude's dashboard-building logic depend on them.
"""

from __future__ import annotations

from pydantic import BaseModel


class ReportMetadata(BaseModel):
    generated_at: str
    gameweek: int
    upcoming_gameweek: int
    team_id: int
    data_quality_flags: list[str] = []


class PlayerSnapshotOut(BaseModel):
    player_id: int
    web_name: str
    position: str
    team_id: int
    now_cost_millions: float
    purchase_price_millions: float
    sell_price_millions: float
    selected_by_percent: float | None
    total_points: int | None
    event_points: int | None
    form: float | None
    status: str
    news: str | None
    in_starting_xi: bool
    is_captain: bool
    is_vice_captain: bool


class SquadAssessment(BaseModel):
    bank_millions: float
    squad_value_millions: float
    free_transfers_available: int
    chips_available: list[str]
    chips_used: list[dict]
    players: list[PlayerSnapshotOut]


class PlayerFormOut(BaseModel):
    player_id: int
    web_name: str
    position: str
    form_score: float
    games_played: int
    last_season_rate: float
    season_rate: float
    recent_rate_adjusted: float
    used_position_fallback: bool


class FixtureRunEntryOut(BaseModel):
    gameweek: int
    opponent_team_id: int
    opponent_name: str
    is_home: bool
    difficulty: int | None


class PlayerXptsOut(BaseModel):
    player_id: int
    web_name: str
    position: str
    xpts_next_gw: float
    xpts_horizon: float
    opponent_team_id: int | None
    is_home: bool | None
    p_full_involvement: float
    reasoning: str
    fixture_run: list[FixtureRunEntryOut] = []
    transfers_in_event: int = 0
    transfers_out_event: int = 0
    defcon_per90: float = 0.0
    defcon_percentile: float | None = None  # 0-100 within this player's position, across the full league pool
    minutes_stdev: float = 0.0  # game-to-game std dev of minutes played this season — high = unpredictable, not just low-share
    confidence: str = "medium"  # low/medium/high — how much to trust this specific estimate, not the xPts value itself


class TeamStrengthOut(BaseModel):
    team_id: int
    team_name: str
    games_played: int
    actual_goals_for: int
    actual_goals_against: int
    attack_xg: float
    defense_xgc: float
    attack_overperformance: float
    defense_overperformance: float
    attack_index: float
    defense_index: float
    attack_sos_adjustment: float = 0.0
    defense_sos_adjustment: float = 0.0
    # Rolling recent-form window (last 5 finished gameweeks) and the
    # season+recent blend that fixtures are actually scored with — see
    # team_strength.py's TeamStrengthResult docstring.
    recent_attack_index: float = 0.0
    recent_defense_index: float = 0.0
    recent_games_played: int = 0
    blended_attack_index: float = 0.0
    blended_defense_index: float = 0.0


class ValuePickOut(BaseModel):
    player_id: int
    web_name: str
    position: str
    now_cost_millions: float
    selected_by_percent: float
    xpts_horizon: float
    score: float


class AnalysisSection(BaseModel):
    form_by_player: dict[int, PlayerFormOut] = {}
    xpts_by_player: dict[int, PlayerXptsOut] = {}
    team_strength: list[TeamStrengthOut] = []
    top_differentials: dict[str, list[ValuePickOut]] = {}
    top_template_picks: dict[str, list[ValuePickOut]] = {}


class TransferMoveOut(BaseModel):
    player_id: int
    web_name: str
    position: str
    price_millions: float


class TransferOptionOut(BaseModel):
    transfers_in: list[TransferMoveOut]
    transfers_out: list[TransferMoveOut]
    transfers_made: int
    hits_taken: int
    hit_cost_applied: int
    gross_xpts: float
    net_xpts: float
    budget_remaining_millions: float
    feasible: bool


class TransferRecommendationOut(BaseModel):
    recommended: str  # "bank" | "hit"
    margin: float
    reasoning: list[str]
    banked_option: TransferOptionOut
    hit_option: TransferOptionOut


class LineupPlayerOut(BaseModel):
    player_id: int
    web_name: str
    position: str
    xpts_next_gw: float


class LineupOut(BaseModel):
    starting_xi: list[LineupPlayerOut]
    bench_order: list[LineupPlayerOut]
    captain: LineupPlayerOut | None
    vice_captain: LineupPlayerOut | None
    projected_points: float
    based_on: str  # "current_squad" | "recommended_squad"


class ChipAdviceOut(BaseModel):
    chip_name: str
    recommended_now: bool
    reasoning: str
    best_window_gw: int | None = None


class ChipAdviceBundleOut(BaseModel):
    captain: ChipAdviceOut
    wildcard: ChipAdviceOut
    free_hit: ChipAdviceOut
    bench_boost: ChipAdviceOut
    triple_captain: ChipAdviceOut
    blank_gameweeks: dict[int, list[int]] = {}
    double_gameweeks: dict[int, list[int]] = {}


class NewsOverrideOut(BaseModel):
    player_id: int
    web_name: str
    status: str | None = None
    chance_of_playing_override: int | None = None
    role_note: str | None = None
    role_direction: str | None = None
    set_piece_note: str | None = None
    note: str | None = None
    source: str | None = None


class UnderstatSummaryOut(BaseModel):
    available: bool
    mapped_players: int
    reasoning: str


class RivalStandingOut(BaseModel):
    league_id: int
    league_name: str
    team_id: int
    entry_name: str
    player_name: str
    rank: int
    total_points: int
    gap_to_me: int  # positive = I'm ahead, negative = they're ahead


class RivalOwnershipOut(BaseModel):
    player_id: int
    web_name: str
    rivals_owning: int
    rivals_captaining: int
    total_rivals: int
    owned_by: list[str] = []
    captained_by: list[str] = []


class RivalAnalysisOut(BaseModel):
    # Informational only — deliberately not wired into transfer_recommendation,
    # chip_advice, or xpts scoring anywhere. Context for a conversation, not
    # an input the automated optimizer acts on (see memory: fpl-model-project
    # — priority stays raw accuracy; rival-awareness is a secondary, growing-
    # over-the-season lens, not something that overrides EV-based picks).
    standings: list[RivalStandingOut] = []
    squad_ownership: dict[int, RivalOwnershipOut] = {}


class Report(BaseModel):
    metadata: ReportMetadata
    squad: SquadAssessment
    analysis: AnalysisSection | None = None
    transfer_recommendation: TransferRecommendationOut | None = None
    chip_advice: ChipAdviceBundleOut | None = None
    current_lineup: LineupOut | None = None
    recommended_lineup: LineupOut | None = None
    news_overrides_applied: list[NewsOverrideOut] = []
    understat_summary: UnderstatSummaryOut | None = None
    rival_analysis: RivalAnalysisOut | None = None
