#!/usr/bin/env python3
"""Example: read a CBS GBA persons table, filter to residents in a target
birth-year range, write the cleaned table to the path declared under
`paths.cleaned_data` in the config.

Workflow for a non-technical user:
  1. Discover paths once with cbs.find_latest, then paste them into
     config_data.yml under `datasets`. For example, in a Python REPL:
         >>> import cbs
         >>> cbs.find_latest("G:/Bevolking/GBAPERSOONTAB/2023",
         ...                 "GBAPERSOON*TABV*.sav")
  2. Periodically (or when something breaks), check whether every path
     still exists:
         python cbs.py config_data.yml
     This prints OK/MISS for every dataset and suggests a newer version
     for any file CBS replaced. Paste the suggestion into the config.
  3. Run this script to load and process the data.

This script uses polars (`pip install polars`). cbs.read_from_config
returns polars by default; if polars isn't installed, it falls back to
pandas — in which case rewrite the filter block in pandas syntax.
"""

from pathlib import Path

import polars as pl
import yaml

import cbs

CONFIG = Path("config_data.yml")
config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))

# 1) Read GBA persons. This dataset is a SAV file, so read_from_config
#    reads it eagerly. RINPERSOON is auto-coerced to string so leading
#    zeros are preserved.
data = cbs.read_from_config("GBAPERSOONTAB", config, year=2023)

# 2) Apply project-specific filters. Parameters come from the config so a
#    collaborator reproduces the result by reading one file; the LOGIC
#    (which column, how filters combine) stays here in plain polars.
params = config["parameters"]
data = (
    data
    .filter(pl.col("RINPERSOONS") == params["resident_value"])
    .filter(pl.col("GBAGEBOORTEJAAR").is_between(
        params["birth_year_min"], params["birth_year_max"]
    ))
)

# 3) Write the cleaned dataframe to the file declared in config. Other
#    scripts in the project read from the same path, so cleaned data has
#    one canonical location.
path_clean = Path(config["paths"]["cleaned_data"])
path_clean.parent.mkdir(parents=True, exist_ok=True)
if path_clean.suffix.lower() == ".parquet":
    data.write_parquet(path_clean)
else:
    data.write_csv(path_clean)
print(f"Wrote {len(data):,} rows to {path_clean}")
