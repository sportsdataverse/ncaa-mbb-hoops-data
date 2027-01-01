"""Tests for ingest.py -- LOCAL mode only, hermetic (no network)."""

import gzip
import json

import polars as pl

from ncaa_mbb_data_build.ingest import read_parsed, season_contest_ids

PARSED = {
    "contest_id": "12345",
    "pbp": [{"a": 1}],
    "lineups": [],
    "player_box": [{"b": 2}],
    "team_box": [{"c": 3}],
    "shots": [],
    "possessions": [{"d": 4}],
}


def test_read_parsed_returns_exact_dict(tmp_path):
    json_dir = tmp_path / "mbb" / "json"
    json_dir.mkdir(parents=True)
    (json_dir / "12345.json").write_text(json.dumps(PARSED), encoding="utf-8")

    result = read_parsed("12345", raw_root=tmp_path)

    assert result == PARSED
    assert isinstance(result["contest_id"], str)


def test_read_parsed_missing_file_returns_none(tmp_path):
    assert read_parsed("00000", raw_root=tmp_path) is None


def test_read_parsed_malformed_json_returns_none(tmp_path):
    json_dir = tmp_path / "mbb" / "json"
    json_dir.mkdir(parents=True)
    (json_dir / "99999.json").write_text("{not valid json", encoding="utf-8")

    assert read_parsed("99999", raw_root=tmp_path) is None


def test_read_parsed_reads_a_compressed_game_and_prefers_it(tmp_path):
    """The raw repo replaces the plain file with ``.json.gz``; where both exist the plain one is older."""
    json_dir = tmp_path / "mbb" / "json"
    json_dir.mkdir(parents=True)
    (json_dir / "12345.json.gz").write_bytes(
        gzip.compress(json.dumps(PARSED).encode("utf-8"))
    )

    assert read_parsed("12345", raw_root=tmp_path) == PARSED
    (json_dir / "12345.json").write_text(
        json.dumps({**PARSED, "pbp": []}), encoding="utf-8"
    )
    assert read_parsed("12345", raw_root=tmp_path) == PARSED


def test_read_parsed_cut_short_gzip_returns_none(tmp_path):
    json_dir = tmp_path / "mbb" / "json"
    json_dir.mkdir(parents=True)
    (json_dir / "12345.json.gz").write_bytes(
        gzip.compress(json.dumps(PARSED).encode("utf-8"))[:-12]
    )

    assert read_parsed("12345", raw_root=tmp_path) is None


def test_read_parsed_http_reads_a_compressed_game_once_then_the_cache(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("NCAA_MBB_CACHE", str(tmp_path / "cache"))
    calls = []

    class _Gz:
        content = gzip.compress(json.dumps(PARSED).encode("utf-8"))
        status_code = 200

    monkeypatch.setattr("requests.get", lambda url, timeout: calls.append(url) or _Gz())

    for _ in range(2):
        assert read_parsed("12345", raw_root="https://example.com/custom/mbb") == PARSED
    assert calls == ["https://example.com/custom/mbb/json/12345.json.gz"]


def _master_df() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "contest_id": ["b", "a", "c"],
            "season": ["2026", "2026", "2025"],
            "captured": [True, True, True],
        },
        schema={"contest_id": pl.Utf8, "season": pl.Utf8, "captured": pl.Boolean},
    )


def test_season_contest_ids_filters_and_sorts(tmp_path):
    (tmp_path / "mbb").mkdir()
    _master_df().write_parquet(tmp_path / "mbb" / "mbb_schedule_master.parquet")

    ids = season_contest_ids(2026, raw_root=tmp_path)

    assert ids == ["a", "b"]
    assert all(isinstance(i, str) for i in ids)


def test_season_contest_ids_legacy_unprefixed_name_fallback(tmp_path):
    # The raw repo still writes the pre-D33 unprefixed name; the reader must
    # keep working against it until the writer renames.
    (tmp_path / "mbb").mkdir()
    _master_df().write_parquet(tmp_path / "mbb" / "schedule_master.parquet")

    assert season_contest_ids(2026, raw_root=tmp_path) == ["a", "b"]


def test_season_contest_ids_missing_parquet_returns_empty(tmp_path):
    assert season_contest_ids(2026, raw_root=tmp_path) == []


def test_a_game_listed_twice_is_built_once(tmp_path):
    """Iowa and Virginia Tech, 2026-11-10: 6638547 repeats 6670672."""
    (tmp_path / "mbb").mkdir(parents=True)
    path = tmp_path / "mbb" / "mbb_schedule_master.parquet"
    rows = {
        "contest_id": ["6638547", "6670672", "6670673"],
        "season": ["2027"] * 3,
        "captured": [True] * 3,
    }
    master = pl.DataFrame(rows)
    master.write_parquet(path)
    assert season_contest_ids(2027, raw_root=tmp_path) == ["6670672", "6670673"]

    # without the kept copy the other one is all there is
    master.filter(pl.col("contest_id") != "6670672").write_parquet(path)
    assert season_contest_ids(2027, raw_root=tmp_path) == ["6638547", "6670673"]
