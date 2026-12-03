# fpl-model

A personal decision-support tool for Fantasy Premier League. It projects
each player's expected points for upcoming fixtures and uses that to help
with transfer, lineup, captaincy and chip decisions. The idea behind it is
straightforward: back every recommendation with fresh data pulled directly
from the FPL API, and compare players only within their own position,
rather than relying on memory, reputation, or a single blended ranking
across positions.

## How it works

The model runs as a pipeline, each step feeding the next:

1. **Ingest** — pulls fresh player, fixture and squad data from the FPL API (and Understat, if available) into a local database.
2. **Squad state** — reads the current squad, bank, free transfers and available chips.
3. **Team strength** — scores each club's attack and defense from this season's actual and expected goals.
4. **Form** — blends each player's scoring rate from past seasons, this season to date, and recent matches.
5. **Expected points** — projects each player's points for upcoming fixtures, broken down by position-relevant components (attacking returns, clean sheets, defensive contributions, bonus points).
6. **Transfer optimiser** — works out the best squad change available within the rules, comparing a free-transfer option against taking a hit.
7. **Lineup optimiser** — picks the best starting XI, captain and vice-captain from the squad.
8. **Chip rules** — checks whether a wildcard, free hit, bench boost or triple captain is worth playing.
9. **Report** — writes everything to a single output file.

An optional manual news file can feed in information the FPL API doesn't
cover — such as injury updates or appearances in cup and European
competitions — which the model folds into the form and expected-points
steps alongside everything it pulls automatically.

## Data sources

- **The official FPL API** — prices, ownership, player and fixture stats, and the current squad, pulled fresh on each run.
- **Understat** (optional) — supplementary underlying-stats data; the model continues normally if this isn't reachable.
- **A manual news file** — optional and user-maintained, for information not covered by the FPL API.

## Project structure

```
fpl-model/
├── src/fpl_model/
│   ├── data/        fetching and caching data from the FPL API and Understat
│   ├── storage/     the local database and the queries run against it
│   ├── analysis/    team strength, player form, expected points, and related calculations
│   ├── optimizer/   the transfer, lineup and chip-timing logic
│   └── report/      turns the analysis into a single output report
├── tests/           automated tests for the code above
└── analysis/        read-only scripts that compare saved reports with actual results
```
