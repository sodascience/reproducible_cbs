# Reproducible science using CBS

The materials on this page are [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) licensed.

![cc](https://mirrors.creativecommons.org/presskit/icons/cc.svg) ![by](https://mirrors.creativecommons.org/presskit/icons/by.svg)

CBS microdata projects are difficult to share and rerun because the raw data stay inside the CBS Remote Access environment. That makes small project choices especially important: which files were used, which versions, which columns, which filter values, and where cleaned outputs were saved.

This workflow gives researchers a lightweight way to make those choices explicit without learning a new pipeline framework.

It has three components:

- **A recommended project structure**: a simple folder layout for scripts, generated data, and results.
- **A config file**: one `config_data.yml` file that records CBS paths, dataset versions, selected variables, parameters, and output locations.
- **Optional CBS helper functions**: small R and Python helpers for common tasks such as finding the latest file version, checking paths, and reading data from the config.

You can use only the structure and config file, or you can also use the helper functions for a smoother workflow.

The core idea is simple:

> Keep data choices in one readable config file. Keep analysis logic in ordinary R or Python scripts.

## Table of contents

- [The problem](#the-problem)
- [From messy project folders to a recommended layout](#from-messy-project-folders-to-a-recommended-layout)
- [From hidden file paths to `config_data.yml`](#from-hidden-file-paths-to-config_datayml)
- [The configuration file](#the-configuration-file)
  - [What belongs in the config?](#what-belongs-in-the-config)
  - [How to create the file](#how-to-create-the-file)
  - [Read from the config in your analysis scripts](#read-from-the-config-in-your-analysis-scripts)
  - [Verify that the paths still exist](#verify-that-the-paths-still-exist)
- [Configuration reference](#configuration-reference)
- [Helper reference](#helper-reference)
- [Reproducibility caveats](#reproducibility-caveats)
- [Equivalent in Python](#equivalent-in-python)

## The problem

CBS scripts often contain many hard-coded paths:

```r
read_sav("G:/Bevolking/GBAPERSOONTAB/2023/GBAPERSOON2023TABV1.sav")
```

This works until it does not. A file path may change, CBS may replace `V1` with `V2`, or a collaborator may not know which version, year, or columns were used. Output paths, filter values, cohort definitions, and missing-value codes may also be scattered across several scripts.

The result is not usually a dramatic software failure. It is something more familiar: a project that is hard to inspect, hard to rerun, and hard to hand over.

This workflow solves that practical problem by making data choices explicit.

## From messy project folders to a recommended layout

A reproducible CBS project does not need a complicated folder structure. A flat project folder with a small number of numbered scripts is usually enough.

The important thing is that data choices, output paths, and project parameters are declared once in `config_data.yml`, while the R or Python scripts contain the actual analysis logic.

```txt
my_project/
├─ config_data.yml              --> Declares datasets, parameters, and output paths
├─ cbs.R                        --> Optional R helper functions
├─ cbs.py                       --> Optional Python helper functions
├─ 01_load_and_process_data.R
├─ 02_main_analysis.R
├─ 03_create_visualization.R
├─ processed_data/
│  ├─ sample_filtered.parquet  --> Output of script 1, to be read by 2/3
│  └─ robustness_test.parquet  
└─ results/
   └─ summary_statistics.svg   --> Images, cleaned tables go here

```

Generated outputs belong in folders such as `processed_data/` and `results/`. Their locations should be declared in `config_data.yml` so other scripts can read from the same paths. If you change the output path once in the config, every script that reads from the config gets updated.


## The configuration file: `config_data.yml`

Instead of scattering CBS file paths and project parameters across many scripts, you declare them once in `config_data.yml`.

The config file is not code in the usual sense. It is a structured YAML file. YAML is useful here because it is readable by both humans and code. You can open it in a text editor, discuss it with collaborators, and read it from any programming language.

> These are the files, variables, parameters, and output locations used in this project.

This helps you:

- check whether the code still works when CBS file versions change
- avoid accidentally using different files at different moments
- make paths, variables, and project parameters visible to collaborators
- keep output paths for cleaned data and figures in one place
- reduce copy-paste errors across scripts
- make the project easier to inspect before publication, archiving, or handover

The optional R and Python helper functions then use the config to discover, verify, and read the data.

## Structure of the configuration file

A typical `config_data.yml` has three top-level sections:

- `paths`: shared project paths
- `parameters`: project-level choices, such as filter values or cohort definitions
- `datasets`: the CBS datasets used by the project

Example:

```yaml
# Shared project paths
paths:
  cleaned_data: "processed_data/sample_filtered.parquet" # recommended: parquet for R/Python, or rds for R-only projects
  results: "results"

# Decisions used when filtering or processing data
parameters:
  resident_value: "R"
  birth_year_min: 2000
  birth_year_max: 2004

# Origin of the datasets
datasets:
  GBAPERSOONTAB:
    description: Person background table
    path_sav:
      2023: "G:/Bevolking/GBAPERSOONTAB/2023/GBAPERSOON2023TABV2.sav"
    columns:
      - RINPERSOONS
      - RINPERSOON
      - GBAGEBOORTEJAAR

  INPATAB:
    description: Income panel table
    path_sav:
      2022: "G:/InkomenBestedingen/INPATAB/INPATAB2022V3.sav"
    paths:
      2022: "G:/InkomenBestedingen/INPATAB/geconverteerde data/INPATAB2022V3.csv"
    columns:
      - RINPERSOONS
      - RINPERSOON
      - INPBELI
    missing_values:
      - 9999999999.0
    missing_columns:
      - INPBELI

  VSLPOSTCODEBUS:
    description: Current postcode-address BUS table
    path_sav: "G:/BouwenWonen/VSLPOSTCODEBUS/VSLPOSTCODEBUSV5.sav"
```

Every dataset must have `path_sav`. This is the SPSS file used to read column metadata. That matters because CBS identifiers and other columns often need specific types. For example, identifiers such as `RINPERSOON` should stay strings so leading zeros are not lost.

If the data should be read directly from the SAV file, `path_sav` is enough. If the data should be read from another file, such as a CSV in CBS's `geconverteerde data/` folder, use `paths` for the read path and `path_sav` for the metadata source.

### What belongs in the config?

A useful rule of thumb:

> Values in the config, logic in the script.

Good things to put in `config_data.yml`:

- CBS tables used by the project
- file paths and years
- columns to read
- missing-value sentinel codes
- cohort definitions
- code lists
- output paths

Good things to keep in R or Python:

- joins
- filters involving multiple columns
- recoding logic
- aggregations
- models
- plots

The config is a readable record of project choices.

### How to create the file

There are two ways to create `config_data.yml`.

#### Option 1: create it by hand

You can browse the CBS `G:/` drive, find the files you need, and paste the paths into the config manually. This is often enough for small projects.

#### Option 2: use the helper functions

The helper functions can search a folder and return the latest versioned file that matches a pattern. This is useful since CBS tables have names like `GBAPERSOON2023TABV1.sav`, `GBAPERSOON2023TABV2.sav`, and so on.

For example, to find the latest version of `GBAPERSOONTAB` in R:

```r
source("cbs.R")

cbs_find_latest(
  "G:/Bevolking/GBAPERSOONTAB/2023",
  "GBAPERSOON*TABV*.sav"
)
```

Paste the returned path into `config_data.yml`.

The helper does not update the config automatically. This is intentional: changes to the data source should remain visible and deliberate.

### Read from the config in your analysis scripts

Once the config exists, your analysis script can read from it.

```r
source("cbs.R")

CONFIG <- "config_data.yml"
config <- yaml::read_yaml(CONFIG, fileEncoding = "UTF-8")

# OPTION 1: read the file yourself
# This works, but you must manually keep paths, columns, and metadata handling consistent.
data <- haven::read_sav(
  config$datasets$GBAPERSOONTAB$path_sav[["2023"]],
  col_select = c(RINPERSOONS, RINPERSOON, GBAGEBOORTEJAAR)
)

# OPTION 2: import the cbs.R file (it's free) and use the cbs.R helper
# Pass the dataset name and the year.
# The helper reads the path, columns, metadata, and missing-value rules from the config.
data <- cbs_read_from_config("GBAPERSOONTAB", config, year = 2023)

params <- config$parameters
data <- data |>
  dplyr::filter(RINPERSOONS == params$resident_value) |>
  dplyr::filter(
    dplyr::between(
      GBAGEBOORTEJAAR,
      params$birth_year_min,
      params$birth_year_max
    )
  )

path_clean <- config$paths$cleaned_data
dir.create(dirname(path_clean), recursive = TRUE, showWarnings = FALSE)
arrow::write_parquet(data, path_clean)
```

The helper keeps the data-loading choices in the config, while the script keeps the analytical logic visible. The filter still lives in the script, because it is part of the analysis. The values used by the filter, such as the birth-year range, live in the config.

### Verify that the paths still exist

CBS may replace a file version over time. To check whether every path in the config is still valid, run:

```r
source("cbs.R")

cbs_verify_paths("config_data.yml")
```

The helper reports each path as:

| Status | Meaning |
|---|---|
| `OK` | The file exists and is readable |
| `DENIED` | The file exists, but you do not have read permission |
| `MISS` | The file does not exist |

For missing files, the helper searches the same folder for a newer version and suggests a replacement when it can find one.

Example output:

```txt
  OK      GBAPERSOONTAB[2023]
  MISS    INPATAB[2022]: G:/InkomenBestedingen/INPATAB/geconverteerde data/INPATAB2022V2.csv
          suggested: G:/InkomenBestedingen/INPATAB/geconverteerde data/INPATAB2022V3.csv
  OK      VSLPOSTCODEBUS
```

The helper does not edit the config automatically. Copy any suggested replacement by hand so changes remain explicit.

## Configuration reference

### Top-level sections

| Section | Purpose |
|---|---|
| `paths` | Shared input/output locations, such as `cleaned_data` and `results` |
| `parameters` | Project choices such as years, code lists, filter values, and cutoffs |
| `datasets` | CBS datasets used by the project |

### Dataset fields

Every dataset entry must have:

| Field | Purpose |
|---|---|
| `path_sav` | SAV file used as the data source or as the metadata source |

Optional fields:

| Field | Purpose |
|---|---|
| `description` | Human-readable description of the dataset |
| `path` | A single, year-less read path |
| `paths` | A dictionary of read paths keyed by year |
| `columns` | Columns to keep; omit to read all columns |
| `missing_values` | Sentinel values to replace with `NA` |
| `missing_columns` | Columns where missing-value replacement should be applied |

If neither `path` nor `paths` is specified, the helper reads directly from `path_sav`.

Use `paths` when a dataset is year-indexed:

```yaml
INPATAB:
  path_sav:
    2021: "G:/InkomenBestedingen/INPATAB/INPATAB2021V3.sav"
    2022: "G:/InkomenBestedingen/INPATAB/INPATAB2022V3.sav"
  paths:
    2021: "G:/InkomenBestedingen/INPATAB/geconverteerde data/INPATAB2021V3.csv"
    2022: "G:/InkomenBestedingen/INPATAB/geconverteerde data/INPATAB2022V3.csv"
```

Then pass the year when reading:

```r
data <- cbs_read_from_config("INPATAB", config, year = 2022)
```

## Helper reference

### R

The R helper uses `cbs_*` function names:

| Function | Purpose |
|---|---|
| `cbs_find_latest(folder, pattern)` | Find the highest-versioned readable file matching a pattern |
| `cbs_verify_paths(config_path)` | Check every declared path in the config |
| `cbs_read_from_config(name, config, year = NULL)` | Read a dataset declared in the config |
| `cbs_read_dataset(...)` | Low-level reader for one file |

The helpers are optional. You can still use the recommended project structure and `config_data.yml` without using the helper functions.

For the R examples, install `yaml`, `haven`, `readr`, `dplyr`, and `tidyselect`. If `paths.cleaned_data` ends in `.parquet`, `process_example.R` also uses `arrow`.

## Reproducibility caveats

This workflow documents which CBS files your scripts intend to read. It does not freeze the contents of those files.

If CBS replaces `V2` with `V3` and you update the config, your script will read the new file. The config is a record of intent, not a content hash.

This is usually enough for many CBS projects because versioned files normally receive new version numbers when they change. If you need stronger guarantees, record the file versions and run dates in your project log.

This workflow also does not make restricted microdata open. It only documents the paths, versions, columns, and parameters used in the analysis.


## Equivalent in Python

The same workflow can be used from Python. The structure is the same:

1. read `config_data.yml`
2. use `cbs.find_latest(...)` to discover paths when needed
3. use `cbs.verify_paths(...)` to check whether paths still exist
4. use `cbs.read_from_config(...)` to read a declared dataset
5. keep analysis logic in Python

Polars is the recommended option in Python because it is fast and works well with large CBS files, especially CSV files in CBS's converted-data folders. The helper returns a polars DataFrame by default, and can return a LazyFrame with `lazy=True` for CSV-backed datasets.

### Find the latest version of a CBS file

```python
import cbs

latest = cbs.find_latest(
    "G:/Bevolking/GBAPERSOONTAB/2023",
    "GBAPERSOON*TABV*.sav"
)

print(latest)
```

Paste the returned path into `config_data.yml`.

### Verify paths

```python
import cbs

cbs.verify_paths("config_data.yml")
```

### Read from the config

```python
from pathlib import Path

import polars as pl
import yaml

import cbs

CONFIG = Path("config_data.yml")
config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))

data = cbs.read_from_config("GBAPERSOONTAB", config, year=2023)

params = config["parameters"]
data = (
    data
    .filter(pl.col("RINPERSOONS") == params["resident_value"])
    .filter(
        pl.col("GBAGEBOORTEJAAR").is_between(
            params["birth_year_min"],
            params["birth_year_max"]
        )
    )
)

path_clean = Path(config["paths"]["cleaned_data"])
path_clean.parent.mkdir(parents=True, exist_ok=True)
data.write_parquet(path_clean)
```

### Use lazy reading for large files

For large CSV-backed CBS files, use `lazy=True`. This returns a polars LazyFrame, so filtering and column selection can be optimized before the data is collected. It is not useful for SAV files because they are read eagerly through pyreadstat.

```python
from pathlib import Path

import polars as pl
import yaml

import cbs

CONFIG = Path("config_data.yml")
config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))

income = (
    cbs.read_from_config("INPATAB", config, year=2022, lazy=True)
    .filter(pl.col("INPBELI").is_not_null())
    .collect()
)

path_clean = Path(config["paths"]["cleaned_data"])
path_clean.parent.mkdir(parents=True, exist_ok=True)
income.write_parquet(path_clean)
```


## Contact

This project is developed and maintained by the [ODISSEI Social Data
Science (SoDa)](https://odissei-soda.nl/) team.

<img src="https://odissei-soda.nl/images/logos/soda_logo.svg" alt="SoDa logo" width="250px"/>

For questions about this repository, you can contact us at [soda@odissei-data.nl](mailto:soda@odissei-data.nl) or create an issue.
