"""Tiny helper for CBS microdata.

Public API:

    cbs.read_config(path="config_data.yml")    → read the YAML without rewriting it
    cbs.dataset_names(config)                  → list declared datasets
    cbs.dataset_path(name, config, year=None)  → return the dataset read path
    cbs.dataset_sav_path(name, config, year=None) → return the SAV metadata path
    cbs.read_spss_metadata(path)               → read SAV schema and missing rules
    cbs.find_latest(folder, glob)              → highest-versioned file in a folder
    cbs.verify_paths(config_path)              → check every dataset path still exists
    cbs.read_from_config(name, config, year=None, ...)  → read a declared dataset
    cbs.read_dataset(path, ...)                → low-level: read any SAV/CSV by path

Stdlib only except for PyYAML; pandas/polars and pyreadstat are imported
lazily inside the read functions."""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path

import yaml

VERSION = re.compile(r"V(\d+)", re.IGNORECASE)


def read_config(config_path="config_data.yml") -> dict:
    """Read a YAML config file without writing it back.

    This is intentionally tiny and read-only: comments, ordering, and
    indentation in ``config_data.yml`` stay exactly as they are because
    the helper never serializes the YAML again.
    """
    return yaml.safe_load(Path(config_path).read_text(encoding="utf-8")) or {}


def dataset_names(config: dict) -> list[str]:
    """Names of the datasets declared under ``datasets:``."""
    return list((config.get("datasets") or {}).keys())


def dataset_path(name: str, config: dict, year=None) -> Path:
    """Return the path used to read a dataset, without opening the file."""
    return _resolve(_path_for_year(name, config["datasets"][name], year))


def dataset_sav_path(name: str, config: dict, year=None) -> Path:
    """Return the SAV path used as data source or metadata source."""
    return _resolve(_sav_for_year(name, config["datasets"][name], year))


def read_spss_metadata(sav_path) -> dict:
    """Read schema and variable-specific missing-value rules from a SAV file.

    Returns a small dict with:
        schema: empty pandas DataFrame with SAV-derived dtypes
        missing_values: dict keyed by variable name

    Pass these values to ``read_from_config(..., schema=...,
    missing_values=...)`` when reading a converted CSV that needs SPSS
    column types and user-defined missing values.
    """
    import pyreadstat
    df, meta = pyreadstat.read_sav(str(sav_path), row_limit=1, user_missing=True)
    return {
        "schema": df.iloc[0:0],
        "missing_values": _metadata_missing_values(meta),
    }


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


def read_from_config(name: str, config: dict, year=None, lazy: bool = False,
                     schema=None, missing_values=None, missing_columns=None):
    """Read a dataset declared in ``config`` by name.

    The dataset entry must include ``path_sav:`` — the SAV file used to
    read column types. ``path_sav`` can be a single string or a dict
    keyed by year. The actual read path is determined by ``path:``,
    which can also be a single string or a dict keyed by year. If
    ``path`` is omitted, the SAV path is used as the read path.

    ``config`` is the loaded YAML dict — load it with ``yaml.safe_load``
    in your script and pass it in. Missing-value sentinel handling is an
    optional helper argument, not part of the config file.
    """
    dataset = config["datasets"][name]
    if "path_sav" not in dataset:
        raise ValueError(f"Dataset {name!r} is missing required `path_sav:`")

    if schema is None:
        sav_full = _resolve(_sav_for_year(name, dataset, year))
        schema = _sav_schema(sav_full)

    rel = _path_for_year(name, dataset, year)
    return read_dataset(
        _resolve(rel),
        columns=dataset.get("columns"),
        schema=schema,
        missing_values=missing_values,
        missing_columns=missing_columns,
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
    missing_values: scalar/list of sentinel values, or a dict keyed by
        column name for variable-specific missing-value rules. Rules can
        contain exact values and ranges returned by ``read_spss_metadata``.
    missing_columns: optional list of columns to limit scalar/list
        replacement to. Omit to apply scalar/list replacement across
        every numeric column.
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

    rules = _missing_rules(missing_values, missing_columns)
    if rules:
        if "*" in rules:
            target = list(data.select_dtypes(include="number").columns)
            for col in target:
                data[col] = _pandas_replace_missing(data[col], rules["*"], pd)
        for col, rule in rules.items():
            if col != "*" and col in data.columns:
                data[col] = _pandas_replace_missing(data[col], rule, pd)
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

    rules = _missing_rules(missing_values, missing_columns)
    if rules:
        present = set(data.collect_schema().names())
        expressions = []
        if "*" in rules:
            for col, dtype in data.collect_schema().items():
                if col in present and dtype.is_numeric():
                    expressions.append(_polars_missing_expr(pl, col, rules["*"]))
        for col, rule in rules.items():
            if col != "*" and col in present:
                expressions.append(_polars_missing_expr(pl, col, rule))
        if expressions:
            data = data.with_columns(expressions)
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


def _metadata_missing_values(meta) -> dict:
    rules: dict = {}
    for col, values in (getattr(meta, "missing_user_values", None) or {}).items():
        if values:
            rules.setdefault(col, {"values": [], "ranges": []})["values"].extend(
                _as_list(values)
            )
    for col, ranges in (getattr(meta, "missing_ranges", None) or {}).items():
        for item in _as_list(ranges):
            rule = _range_rule(item)
            if rule is not None:
                rules.setdefault(col, {"values": [], "ranges": []})["ranges"].append(rule)
    return {col: rule for col, rule in rules.items() if rule["values"] or rule["ranges"]}


def _sav_for_year(name: str, dataset: dict, year) -> str:
    """Pick the SAV metadata path for a given year. ``path_sav`` may be a
    single string (used for any year) or a dict keyed by year."""
    sav = dataset["path_sav"]
    if isinstance(sav, dict):
        return _year_value(name, sav, year, "path_sav")
    return sav


def _resolve(path: str) -> Path:
    """Return the config path exactly as declared."""
    return Path(path)


def _path_for_year(name: str, dataset: dict, year) -> str:
    """Pick the read path. Falls back to ``path_sav`` if ``path`` is
    omitted, which is typical for SAV-only datasets."""
    if "path" in dataset:
        path = dataset["path"]
        if isinstance(path, dict):
            return _year_value(name, path, year, "path")
        if year is not None:
            raise ValueError(f"Dataset {name!r} has a single `path:`; drop year=...")
        return path
    return _sav_for_year(name, dataset, year)


def _year_value(name: str, mapping: dict, year, field: str) -> str:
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
    """Yield (label, resolved_path) pairs for verify_paths: the read path
    plus path_sav if it isn't already one of them. The ``(sav)`` suffix
    only appears when path_sav is a separate file from the read path."""
    seen = set()
    has_read_path = "path" in dataset
    if "path" in dataset:
        path = dataset["path"]
        if isinstance(path, dict):
            for year, path_year in path.items():
                full = _resolve(path_year)
                seen.add(str(full))
                yield f"{name}[{year}]", full
        else:
            full = _resolve(path)
            seen.add(str(full))
            yield name, full
    sav = dataset.get("path_sav")
    suffix = " (sav)" if has_read_path else ""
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


def _missing_rules(missing_values, missing_columns=None) -> dict:
    if not missing_values:
        return {}
    if isinstance(missing_values, dict):
        rules: dict = {}
        for col, raw_rule in missing_values.items():
            rule = _split_missing_rule(raw_rule)
            if rule["values"] or rule["ranges"]:
                rules[col] = rule
        return rules
    rule = _split_missing_rule(missing_values)
    if missing_columns:
        return {col: rule for col in _as_list(missing_columns)}
    return {"*": rule}


def _split_missing_rule(rule) -> dict:
    if isinstance(rule, dict):
        values = _as_list(rule.get("values"))
        ranges = [_range_rule(item) for item in _as_list(rule.get("ranges"))]
        return {"values": values, "ranges": [item for item in ranges if item is not None]}
    return {"values": _as_list(rule), "ranges": []}


def _range_rule(item):
    if isinstance(item, dict):
        lo = item.get("lo")
        hi = item.get("hi")
    elif isinstance(item, (list, tuple)) and len(item) == 2:
        lo, hi = item
    else:
        return None
    return {"lo": lo, "hi": hi}


def _pandas_replace_missing(series, rule: dict, pd):
    mask = series.isin(rule["values"]) if rule["values"] else pd.Series(False, index=series.index)
    for item in rule["ranges"]:
        lo, hi = item["lo"], item["hi"]
        if lo is not None and hi is not None:
            current = series.between(lo, hi)
        elif lo is not None:
            current = series >= lo
        elif hi is not None:
            current = series <= hi
        else:
            continue
        mask = mask | current
    return series.mask(mask, pd.NA)


def _polars_missing_expr(pl, col: str, rule: dict):
    expr = pl.col(col)
    mask = expr.is_in(rule["values"]) if rule["values"] else pl.lit(False)
    for item in rule["ranges"]:
        lo, hi = item["lo"], item["hi"]
        if lo is not None and hi is not None:
            current = expr.is_between(lo, hi)
        elif lo is not None:
            current = expr >= lo
        elif hi is not None:
            current = expr <= hi
        else:
            continue
        mask = mask | current
    return pl.when(mask).then(None).otherwise(expr).alias(col)


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (str, bytes)):
        return [value]
    try:
        return list(value)
    except TypeError:
        return [value]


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
