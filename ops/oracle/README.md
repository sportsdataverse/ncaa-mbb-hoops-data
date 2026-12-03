# Torvik team-rating oracle (league-RAPM external gate)

`ncaa_mbb_torvik.parquet` — Bart Torvik men's T-Rank adjusted efficiencies,
2010–2027 (6,178 team-seasons), crosswalked to stats.ncaa.org team names.

- Source: `https://barttorvik.com/<year>_team_results.csv` (the static CSV;
  `trank.php?csv=1` returns HTTP-200 HTML and must not be used).
- Captured 2026-08-18 by sdv-py `dev/ncaa_rapm/build_oracle.py` (greedy
  claim-consuming name matcher, ≈97% of D-I matched; unmatched tail is
  paren-disambiguated one-offs like `Saint Mary's (CA)`, deliberately not
  fuzzy-matched). Regenerate there and re-copy.
- 2027 (355 teams) added 2026-12-02 from Torvik's in-season CSV, about eight
  games in, by the same script (`--start 2010 --end 2027`). The rebuild
  re-derived every earlier season, and those rows are unchanged. A live
  season's rows go stale as it runs: refresh them before each live-season
  build.
- Columns: `season` (**Utf8**), `team` (stats.ncaa.org name — the join key),
  `torvik_team`, `adjoe`, `adjde`, `barthag`, `adjem` (= adjoe − adjde).
  No null or imputed-zero efficiency rows (verified 2026-08-24).

Consumed by `ops/build_rapm_league.py` gate 3: per-season
Spearman(team_net, adjem) ≥ 0.93 on ≥ 250 joined teams (floors frozen from
the observed 2026-08-24 sweep — min 0.9434, median 0.9653; never lowered).

The live season is refreshed weekly in season by `scripts/cron_weekly_rapm_league.sh`,
which runs `ops/refresh_torvik_oracle.py --league mbb --season <live>` (one static
CSV, the same crosswalk as the sdv-py builder) and commits the oracle when it moves,
so the oracle behind every live-season gate is in git.
