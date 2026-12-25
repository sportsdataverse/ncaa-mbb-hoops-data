# One current game, as published

`../raw_root` was parsed before the player and team ids, the order repairs and the
rebuilt scores were added. `test_schemas.py` needs a game that has them.

Copied unchanged from ncaa-mbb-hoops-raw `main` on 2026-12-25:

- `mbb/json/6457858.json.gz`: Purdue at UCLA, January 20, 2026. It has a shot chart, an ESPN id and a
  repaired rebound, so every column is filled and has its real type.
- `mbb/team_rosters/2026/609692.json`: UCLA's roster.

`mbb/mbb_schedule_master.parquet` was written by hand: one row, that contest.

When the parser adds, drops or retypes a column, copy the game again, run the
test, and bring `schemas.py` and `column_descriptions.yaml` up to date with it.
