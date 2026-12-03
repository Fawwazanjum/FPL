"""Grades a past report's predictions against what actually happened, once
the gameweek it predicted has finished.

Nothing in this codebase previously checked whether xPts predictions
tracked real results — every bug found this season was caught by manually
comparing model output against the user's real account, which only catches
outright defects, not calibration (is the model systematically optimistic?
pessimistic for one position? noisier for volatile-minutes players?). This
is the other half: a standing, repeatable check of prediction accuracy
itself, not just internal consistency (see memory: fpl-model-project).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
from dataclasses import dataclass, field
from pathlib import Path

from fpl_model.storage import repository


@dataclass
class PlayerBacktestRow:
    player_id: int
    web_name: str
    position: str
    predicted_xpts: float
    actual_points: int
    minutes_played: int
    error: float  # actual - predicted; positive = model under-predicted


@dataclass
class PositionBacktestStats:
    position: str
    n_players: int
    mean_error: float
    mean_absolute_error: float
    rmse: float


@dataclass
class BacktestResult:
    gameweek: int
    report_generated_at: str
    report_path: str
    n_players: int
    mean_error: float
    mean_absolute_error: float
    rmse: float
    by_position: dict[str, PositionBacktestStats]
    biggest_underpredictions: list[PlayerBacktestRow] = field(default_factory=list)
    biggest_overpredictions: list[PlayerBacktestRow] = field(default_factory=list)
    rows: list[PlayerBacktestRow] = field(default_factory=list)


def _stats(rows: list[PlayerBacktestRow]) -> tuple[float, float, float]:
    errors = [r.error for r in rows]
    mean_error = statistics.fmean(errors)
    mae = statistics.fmean(abs(e) for e in errors)
    rmse = statistics.fmean(e**2 for e in errors) ** 0.5
    return mean_error, mae, rmse


def run_backtest(conn: sqlite3.Connection, report_path: Path) -> BacktestResult:
    """Grades ONE report's predictions for its `upcoming_gameweek` against
    the actual results for that gameweek, now that they're known. Only
    includes players whose team actually had a recorded fixture that
    gameweek — a player with no player_gw_history row that week (blank
    gameweek, or simply not in the squad) is excluded rather than scored
    against a fabricated 0, since "no game" and "played and scored 0" are
    not the same event."""
    report_path = Path(report_path)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    gameweek = report["metadata"]["upcoming_gameweek"]
    predicted = report["analysis"]["xpts_by_player"]

    actual_rows = repository.get_player_gw_history_for_gw(conn, gameweek)
    actual_by_player = {r["player_id"]: r for r in actual_rows}

    rows: list[PlayerBacktestRow] = []
    for pid_str, pred in predicted.items():
        pid = int(pid_str)
        actual = actual_by_player.get(pid)
        if actual is None:
            continue
        predicted_xpts = pred["xpts_next_gw"]
        actual_points = actual["total_points"] or 0
        rows.append(
            PlayerBacktestRow(
                player_id=pid,
                web_name=pred["web_name"],
                position=pred["position"],
                predicted_xpts=predicted_xpts,
                actual_points=actual_points,
                minutes_played=actual["minutes"] or 0,
                error=actual_points - predicted_xpts,
            )
        )

    if not rows:
        raise ValueError(
            f"No overlap between {report_path.name}'s predictions and recorded results for GW{gameweek} — "
            "that gameweek may not have been played/ingested yet."
        )

    mean_error, mae, rmse = _stats(rows)

    by_position: dict[str, PositionBacktestStats] = {}
    for position in sorted({r.position for r in rows}):
        pos_rows = [r for r in rows if r.position == position]
        pos_mean_error, pos_mae, pos_rmse = _stats(pos_rows)
        by_position[position] = PositionBacktestStats(
            position=position,
            n_players=len(pos_rows),
            mean_error=round(pos_mean_error, 2),
            mean_absolute_error=round(pos_mae, 2),
            rmse=round(pos_rmse, 2),
        )

    # Two independent sorts rather than opposite slices of one sorted list —
    # slicing both ends of a single list breaks (silently returns the same
    # players for both) whenever there are fewer than 20 rows, which a
    # small-report backtest hits often.
    biggest_overpredictions = sorted(rows, key=lambda r: r.error)[:10]  # most negative error first
    biggest_underpredictions = sorted(rows, key=lambda r: r.error, reverse=True)[:10]  # most positive error first

    return BacktestResult(
        gameweek=gameweek,
        report_generated_at=report["metadata"]["generated_at"],
        report_path=str(report_path),
        n_players=len(rows),
        mean_error=round(mean_error, 2),
        mean_absolute_error=round(mae, 2),
        rmse=round(rmse, 2),
        by_position=by_position,
        biggest_underpredictions=biggest_underpredictions,
        biggest_overpredictions=biggest_overpredictions,
        rows=rows,
    )


def _print_report(result: BacktestResult) -> None:
    print(f"GW{result.gameweek} backtest — {result.n_players} players ({result.report_path})")
    print(f"Mean error (bias): {result.mean_error:+.2f}  |  MAE: {result.mean_absolute_error:.2f}  |  RMSE: {result.rmse:.2f}")
    print()
    print("By position:")
    for pos, s in result.by_position.items():
        print(f"  {pos:4s}  n={s.n_players:3d}  bias={s.mean_error:+.2f}  MAE={s.mean_absolute_error:.2f}  RMSE={s.rmse:.2f}")
    print()
    print("Biggest underpredictions (model said low, they scored big):")
    for r in result.biggest_underpredictions:
        print(f"  {r.web_name:15s} {r.position}  predicted={r.predicted_xpts:.1f}  actual={r.actual_points}  error={r.error:+.1f}")
    print()
    print("Biggest overpredictions (model said high, they scored little):")
    for r in result.biggest_overpredictions:
        print(f"  {r.web_name:15s} {r.position}  predicted={r.predicted_xpts:.1f}  actual={r.actual_points}  error={r.error:+.1f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Grade a past report's predictions against actual results.")
    parser.add_argument("report_path", type=Path, help="Path to the report JSON that predicted a now-finished gameweek")
    parser.add_argument("--db", type=Path, default=Path("data/fpl_model.db"))
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    result = run_backtest(conn, args.report_path)
    _print_report(result)


if __name__ == "__main__":
    main()
