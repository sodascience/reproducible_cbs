"""Tiny helper for CBS microdata.

Public API:

    cbs.find_latest(folder, glob)              → highest-versioned file in a folder
    cbs.verify_paths(config_path)              → check every dataset path still exists
    cbs.read_from_config(name, config, year=None, lazy=False)  → read a declared dataset
    cbs.read_dataset(path, ...)                → low-level: read any SAV/CSV by path

Stdlib only except for PyYAML; pandas/polars and pyreadstat are imported
lazily inside the read functions."""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path

import yaml

VERSION = re.compile(r"V(\d+)", re.IGNORECASE)


def find_latest(folder, pattern: str = "*") -> Path:
    """Highest-versioned file in ``folder`` matching glob ``pattern``.
    Use this to discover paths to paste into the config:

        >>> cbs.find_latest("G:/Bevolking/GBAPERSOONTAB/2023", "GBAPERSOON*TABV*.sav")

    Raises FileNotFoundError if nothing matches, or PermissionError if
    the latest match exists but isn't readable. CBS file access is
    granted at the folder level, so checking just the latest is enough
    to diagnose access problems.
    """
    folder = Path(folder)
    matches = [
        p for p in folder.iterdir()
        if p.is_file() and fnmatch.fnmatch(p.name.lower(), pattern.lower())
    ]
    if not matches:
        raise FileNotFoundError(f"No files match {pattern!r} in {folder}")
    latest = max(matches, key=lambda p: (_version_number(p), p.name.lower()))
    if not _can_read(latest):
        raise PermissionError(f"No read permission for {latest}")
    return latest


def verify_paths(config_path) -> None:
    """Check every dataset path in the config (read paths and `path_sav`).
    Flags three conditions per file:
        OK      — file exists and is readable
        DENIED  — file exists but you don't have read permission
        MISS    — file does not exist (a newer version is suggested if found)

    Prints a report; doesn't modify the config — copy any suggested
    replacements in by hand."""
    config = yaml.safe_load(Path(config_path).read_text(encoding="utf-8")) or {}
    for name, dataset in config.get("datasets", {}).items():
        for label, full in _iter_dataset_paths(name, dataset):
            if full.exists():
                if _can_read(full):
                    print(f"  OK      {label}")
                else:
                    print(f"  DENIED  {label}: {full}  (no read permission)")
                continue
            pattern = re.sub(r"V\d+", "V*", full.name, flags=re.IGNORECASE)
            try:
                newer = find_latest(full.parent, pattern)
                print(f"  MISS    {label}: {full}")
                print(f"          suggested: {newer}")
            except (FileNotFoundError, PermissionError):
                print(f"  MISS    {label}: {full}  (no replacement found)")


def read_from_config(name: str, config: dict, year=None, lazy: bool = False):
    """Read a dataset declared in ``config`` by name.

    The dataset entry must include ``path_sav:`` — the SAV file used to
    read column types. ``path_sav`` can be a single string or a dict
    keyed by year (mirroring the structure of ``paths:``). The actual
    read path is determined by ``path:`` (year-less) or ``paths:``
    (year-indexed). Year-indexed datasets require ``year=...``.

    ``config`` is the loaded YAML dict — load it with ``yaml.safe_load``
    in your script and pass it in.
    """
    dataset = config["datasets"][name]
    if "path_sav" not in dataset:
        raise ValueError(f"Dataset {name!r} is missing required `path_sav:`")

    sav_full = _resolve(_sav_for_year(name, dataset, year))
    schema = _sav_schema(sav_full)

    rel = _path_for_year(name, dataset, year)
    return read_dataset(
        _resolve(rel),
        columns=dataset.get("columns"),
        schema=schema,
        missing_values=dataset.get("missing_values"),
        missing_columns=dataset.get("missing_columns"),
        lazy=lazy,
    )


def read_dataset(path, columns=None, schema=None,
                 missing_values=None, missing_columns=None, lazy: bool = False):
    """Read a CBS SAV or CSV file by full path.

    Returns a polars DataFrame by default (collected from a LazyFrame),
    or a polars LazyFrame if ``lazy=True``. Lazy mode only avoids eager
    file reading for CSV inputs; SAV files are read eagerly before being
    converted. Falls back to a pandas DataFrame if polars isn't
    installed.

    columns: optional list of columns to keep. Omit to load every column.
    schema: optional empty pandas DataFrame (typically returned by
        ``_sav_schema``) whose column dtypes are applied when reading CSV
        — preserves leading zeros on CBS identifiers and the right
        numeric width on income columns. Ignored for SAV (the file has
        its own metadata). ``read_from_config`` builds this for you from
        the dataset's ``path_sav`` SAV file.
    missing_values: list of sentinel numbers to replace with NA.
    missing_columns: list of columns to limit the replacement to.
        Omit to apply across every numeric column.
    """
    path = Path(path)
    columns = list(columns) if columns else None
    result = _read_polars(path, columns, schema, missing_values, missing_columns)
    if lazy:
        return result
    return result.collect() if hasattr(result, "collect") else result


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------

def _read_pandas(path, columns, schema, missing_values, missing_columns):
    import pandas as pd
    suffix = path.suffix.lower()
    if suffix == ".sav":
        import pyreadstat
        data, _ = pyreadstat.read_sav(str(path), usecols=columns)
    elif suffix == ".csv":
        dtypes = None
        if schema is not None:
            dtypes = schema.dtypes.to_dict()
            if columns:
                dtypes = {c: dtypes[c] for c in columns if c in dtypes}
        data = pd.read_csv(path, usecols=columns, dtype=dtypes)
    else:
        raise ValueError(f"Unsupported file extension {suffix!r} for {path}")

    if missing_values:
        target = (
            [c for c in missing_columns if c in data.columns]
            if missing_columns
            else list(data.select_dtypes(include="number").columns)
        )
        for col in target:
            data[col] = data[col].replace(list(missing_values), pd.NA)
    return data


def _read_polars(path, columns, schema, missing_values, missing_columns):
    try:
        import polars as pl
    except ImportError:
        return _read_pandas(path, columns, schema, missing_values, missing_columns)

    suffix = path.suffix.lower()
    if suffix == ".csv":
        overrides = {}
        if schema is not None:
            overrides = dict(pl.from_pandas(schema).schema)
            if columns:
                overrides = {c: overrides[c] for c in columns if c in overrides}
        try:
            data = pl.scan_csv(path, schema_overrides=overrides) if overrides else pl.scan_csv(path)
        except Exception:
            data = pl.scan_csv(path)
        if columns:
            data = data.select(columns)
    elif suffix == ".sav":
        import pyreadstat
        df, _ = pyreadstat.read_sav(str(path), usecols=columns)
        data = pl.from_pandas(df).lazy()
    else:
        raise ValueError(f"Unsupported file extension {suffix!r} for {path}")

    if missing_values:
        if missing_columns:
            present = set(data.collect_schema().names())
            cols = [c for c in missing_columns if c in present]
            if cols:
                data = data.with_columns(
                    [pl.col(c).replace(list(missing_values), None) for c in cols]
                )
        else:
            import polars.selectors as cs
            data = data.with_columns(cs.numeric().replace(list(missing_values), None))
    return data


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _sav_schema(sav_path: Path):
    """Empty pandas DataFrame with column dtypes from a SAV file's metadata.

    Reads a single row of the SAV (fast even for big files; pyreadstat's
    ``metadataonly=True`` doesn't populate dtypes correctly) and drops
    it, leaving an empty frame whose ``dtypes`` are correct — string
    identifiers as ``object``, numerics as ``float64``."""
    import pyreadstat
    df, _ = pyreadstat.read_sav(str(sav_path), row_limit=1)
    return df.iloc[0:0]


def _sav_for_year(name: str, dataset: dict, year) -> str:
    """Pick the SAV metadata path for a given year. ``path_sav`` may be a
    single string (used for any year) or a dict keyed by year."""
    sav = dataset["path_sav"]
    if isinstance(sav, dict):
        return _pick_year(name, sav, year, "path_sav")
    return sav


def _resolve(path: str) -> Path:
    """Return the config path exactly as declared."""
    return Path(path)


def _path_for_year(name: str, dataset: dict, year) -> str:
    """Pick the read path. Falls back to ``path_sav`` if neither
    ``path:`` nor ``paths:`` is set (typical for SAV-only datasets,
    where the SAV is both the data and the metadata source)."""
    if "paths" in dataset:
        return _pick_year(name, dataset["paths"], year, "paths")
    if "path" in dataset:
        if year is not None:
            raise ValueError(
                f"Dataset {name!r} has a single `path:` (no year); drop year= "
                f"or convert to a `paths:` dict"
            )
        return dataset["path"]
    return _sav_for_year(name, dataset, year)


def _pick_year(name: str, mapping: dict, year, field: str) -> str:
    keys = {str(k): v for k, v in mapping.items()}
    years = sorted(keys)
    if year is None:
        raise ValueError(
            f"Dataset {name!r}.{field} is year-indexed ({', '.join(years)}); pass year=..."
        )
    if str(year) not in keys:
        raise ValueError(f"Year {year} not in {name!r}.{field} ({', '.join(years)})")
    return keys[str(year)]


def _iter_dataset_paths(name: str, dataset: dict):
    """Yield (label, resolved_path) pairs for verify_paths: the read paths
    plus path_sav if it isn't already one of them. The ``(sav)`` suffix
    only appears when path_sav is a separate file from the read path."""
    seen = set()
    has_read_paths = "paths" in dataset or "path" in dataset
    if "paths" in dataset:
        for year, path in dataset["paths"].items():
            full = _resolve(path)
            seen.add(str(full))
            yield f"{name}[{year}]", full
    elif "path" in dataset:
        full = _resolve(dataset["path"])
        seen.add(str(full))
        yield name, full
    sav = dataset.get("path_sav")
    suffix = " (sav)" if has_read_paths else ""
    if isinstance(sav, dict):
        for year, path in sav.items():
            full = _resolve(path)
            if str(full) not in seen:
                yield f"{name}[{year}]{suffix}", full
                seen.add(str(full))
    elif sav is not None:
        full = _resolve(sav)
        if str(full) not in seen:
            yield f"{name}{suffix}", full


def _can_read(path: Path) -> bool:
    try:
        with path.open("rb"):
            return True
    except OSError:
        return False


def _version_number(path: Path) -> int:
    match = VERSION.search(path.name)
    return int(match.group(1)) if match else -1


if __name__ == "__main__":
    # Convenience CLI: `python cbs.py config_data.yml` runs verify_paths.
    import sys
    if len(sys.argv) > 1:
        verify_paths(sys.argv[1])
    else:
        print("Usage: python cbs.py <config_path>  # checks every dataset path exists")
