"""Read the ncaa-mbb-hoops-raw tree -- from a sibling checkout OR over HTTP.

The Python producer prefers the sibling checkout on disk (sdv-build-data
convention); when unavailable, ``raw_root`` may instead be the
``raw.githubusercontent.com`` base URL (``config.RAW_HTTP_BASE``). Parsed
game payloads -- the 7-key dict the raw repo's ``ncaa_mbb_03_games_parse.write_parsed``
produces (``contest_id``, ``pbp``, ``lineups``, ``player_box``, ``team_box``,
``shots``, ``possessions``) -- live at ``{raw_root}/mbb/json/{contest_id}.json.gz``
or, uncompressed, ``{contest_id}.json`` (both are read);
the season contest-id index at ``{raw_root}/mbb/mbb_schedule_master.parquet``.

NCAA contest ids are strings, not ESPN ints -- ``contest_id`` stays Utf8
everywhere, never cast to Int64.

HTTP mode details: per-game JSON is cached under ``$NCAA_MBB_CACHE``
(default ``.ncaa_mbb_raw_cache``, gitignored) so repeated dataset builds
don't re-fetch the same payloads; ``mbb_schedule_master.parquet`` is small and
fetched fresh every call.
"""

from __future__ import annotations

import gzip
import io
import json
import os
import zlib
from pathlib import Path

import polars as pl

from ncaa_mbb_data_build.config import RAW_ROOT_ENV


def _resolve_root(explicit: str | Path | None) -> Path | str:
    """Resolve the ncaa-mbb-hoops-raw root (arg > env): a local Path or a base URL."""
    val = explicit or os.environ.get(RAW_ROOT_ENV)
    if not val:
        raise RuntimeError(
            f"set {RAW_ROOT_ENV} to the ncaa-mbb-hoops-raw checkout root or its "
            f"raw.githubusercontent base URL, or pass raw_root="
        )
    if isinstance(val, str) and val.startswith(("http://", "https://")):
        return val.rstrip("/")
    return Path(val)


def raw_root(explicit: str | Path | None = None) -> Path | str:
    """Resolve the ncaa-mbb-hoops-raw root (arg > env): a local Path or a base URL."""
    return _resolve_root(explicit)


def _http_get_bytes(url: str) -> bytes | None:
    """GET ``url`` -> bytes; ``None`` on any failure (R tryCatch parity)."""
    import requests

    try:
        resp = requests.get(url, timeout=60)
    except requests.RequestException:
        return None
    return resp.content if resp.status_code == 200 else None


def _cache_root() -> Path:
    return Path(os.environ.get("NCAA_MBB_CACHE", ".ncaa_mbb_raw_cache"))


def _decode_parsed(body: bytes) -> dict | None:
    """One parsed-game file's payload, gunzipped if it is gzip; ``None`` if malformed."""
    try:
        if body[:2] == b"\x1f\x8b":  # the gzip magic; JSON text never starts with it
            body = gzip.decompress(body)
        return json.loads(body)
    except (ValueError, OSError, EOFError, zlib.error):
        return None


def read_parsed(contest_id: str, *, raw_root: str | Path | None = None) -> dict | None:
    """Read one game's parsed JSON; ``None`` if absent/malformed (R tryCatch parity).

    Returns the parser's 7-key contract dict as-is -- never reshaped. The raw
    repo stores a game as ``.json.gz`` or as plain ``.json``; where both exist the
    compressed one is the newer (the writer removes the plain file last). HTTP
    mode caches each payload under ``$NCAA_MBB_CACHE``, in the form it came in.
    """
    root = _resolve_root(raw_root)
    names = (f"{contest_id}.json.gz", f"{contest_id}.json")
    base = (root if isinstance(root, Path) else _cache_root()) / "mbb" / "json"
    for name in names:
        try:
            body = (base / name).read_bytes()
        except FileNotFoundError:
            continue
        except OSError:
            return None
        return _decode_parsed(body)
    if isinstance(root, Path):
        return None
    # `root` is the resolved HTTP base -- honor an explicit raw_root= URL
    # instead of silently falling back to the RAW_HTTP_BASE default.
    for name in names:
        body = _http_get_bytes(f"{root}/json/{name}")
        if body is not None:
            break
    else:
        return None
    payload = _decode_parsed(body)
    if payload is None:
        return None
    try:
        base.mkdir(parents=True, exist_ok=True)
        (base / name).write_bytes(body)
    except OSError:
        pass  # cache is best-effort; the payload is already in hand
    return payload


#: Games stats.ncaa.org lists under two contest ids: the id left out, and the one kept.
#: 6638547 is an unfinished copy with a wrong final score; the other two lack players in
#: their lineups. No other repeat in the men's schedules of 2010 to 2027 (2026-12-31).
#: The same teams can really meet twice in a day or two (2021), so add a pair only after
#: comparing the player lines.
REPEATED_CONTESTS = {
    "6638547": "6670672",  # Iowa, Virginia Tech, 2026-11-10
    "6661061": "6678090",  # South Alabama, Fresno St., 2026-11-27
    "6634732": "6678092",  # South Dakota St., South Alabama, 2026-11-28
}


def _without_repeats(master: pl.DataFrame) -> pl.DataFrame:
    """``master`` without the left-out ids whose kept copy it lists."""
    contest = pl.col("contest_id").cast(pl.Utf8)
    kept = master.filter(contest.is_in(list(REPEATED_CONTESTS.values())))
    listed = set(kept.get_column("contest_id").cast(pl.Utf8).to_list())
    drop = [out for out, keep in REPEATED_CONTESTS.items() if keep in listed]
    return master.filter(~contest.is_in(drop))


def schedule_master(*, raw_root: str | Path | None = None) -> pl.DataFrame | None:
    """The raw repo's whole-history contest index, or ``None`` if absent.

    This is the DENOMINATOR of the D34 schedule master: every contest
    stats.ncaa.org lists for a season, whether or not this repo built
    anything from it. Columns are the raw repo's own
    (``contest_id`` Utf8, ``season`` Utf8, ``captured`` Boolean).

    The prefixed ``mbb/mbb_schedule_master.parquet`` (D33/D36 master naming)
    is canonical; the legacy unprefixed ``mbb/schedule_master.parquet`` is
    read as a fallback until the raw repo (the writer) renames its copy.

    A game listed twice is here once: see :data:`REPEATED_CONTESTS`.
    """
    root = _resolve_root(raw_root)
    names = ("mbb_schedule_master.parquet", "schedule_master.parquet")
    if isinstance(root, Path):
        for name in names:
            f = root / "mbb" / name
            if f.exists():
                return _without_repeats(pl.read_parquet(f))
        return None
    # Same fix as the wbb sibling: use the resolved root, not the
    # hardcoded default, so an explicit raw_root= URL is honored.
    for name in names:
        body = _http_get_bytes(f"{root}/{name}")
        if body is not None:
            return _without_repeats(pl.read_parquet(io.BytesIO(body)))
    return None


def season_contest_ids(season: int, *, raw_root: str | Path | None = None) -> list[str]:
    """Sorted, de-duplicated contest ids for ``season`` from ``mbb_schedule_master.parquet``.

    ``season`` in the schedule is Utf8 (``str(ending_year)``, e.g. the
    2025-26 season is stored as ``"2026"``). Returns ``[]`` if the parquet
    is absent or the season matched nothing.
    """
    df = schedule_master(raw_root=raw_root)
    if df is None:
        return []
    df = df.filter(pl.col("season") == str(season))
    return sorted(df.get_column("contest_id").unique().to_list())
