# Reproducible science using CBS

CBS microdata projects are difficult to share and rerun because the raw data stay inside the CBS Remote Access environment. That makes small project choices especially important: which files were used, which versions, which columns, which filter values, and where cleaned outputs were saved.

A small `config_data.yml` file helps by making those choices visible:
which CBS tables were used, which versions, which columns, which
parameters, and where cleaned outputs are written.

The core idea is:

> Keep data choices in one readable config file. Keep analysis logic in
> ordinary R or Python scripts.

The recommended workflow is:

1. Put input datasets, selected columns, reusable parameters, and output
   paths in `config_data.yml`.
2. In the data-processing script, read the config, filter and combine
   datasets, then write one cleaned output.
3. In later analysis or plotting scripts, read that same output path
   from the config so scripts do not drift apart.

Start with the config file itself. The helper files are introduced only
after the dataset pattern is clear, and they remain optional.


## Tutorials

- [Python](https://sodascience.github.io/reproducible_cbs/tutorial/workflow_python.html)
- [R](https://sodascience.github.io/reproducible_cbs/tutorial/workflow_R.html)
  
## Project Layout

A simple project structure is enough:

```txt
my_project/
├─ config_data.yml
├─ cbs.R
├─ cbs.py
├─ tutorial/
│  ├─ workflow_R.qmd
│  └─ workflow_python.qmd
├─ 01_load_and_process_data.R
├─ 02_main_analysis.R
├─ 03_create_visualization.R
├─ processed_data/
│  └─ sample_filtered.parquet
└─ results/
   └─ summary_statistics.svg
```

Generated files belong in folders such as `processed_data/` and
`results/`. Put those output locations in `config_data.yml` so the data
processing script and later analysis scripts point to the same files.
The `tutorial/` notebooks are the worked examples; your project scripts
can stay focused on the actual analysis.

Rendered tutorials are available at
[tutorial/workflow_R.html](tutorial/workflow_R.html) and
[tutorial/workflow_python.html](tutorial/workflow_python.html).

## The Config File

`config_data.yml` is a human-readable record of the project data inputs.
A typical file has these sections:

| Section | Purpose |
|---|---|
| `output_paths` | Shared output locations, such as cleaned data and results |
| `parameters` | Project choices used by scripts, such as filter values or years |
| `datasets` | CBS microdata tables used by the project |
| `resources` | Optional lookup tables or one-off reference files |

The most important section is `datasets`, because it records the CBS
tables that enter the project. `output_paths` is also important: it
connects the script that creates cleaned data with the scripts that use
that cleaned data later.

```yaml
output_paths:
  cleaned_data: "processed_data/sample_filtered.parquet"
  results: "results"

parameters:
  resident_value: "R"
  birth_year_min: 2000
  birth_year_max: 2004
  female_value: 2  # GBAGESLACHT: 1 = man, 2 = female

datasets:
  GBAPERSOONTAB:
    description: Person background table
    path_sav:
      2023: "G:/Bevolking/GBAPERSOONTAB/2023/GBAPERSOON2023TABV2.sav"
    columns:
      - RINPERSOONS
      - RINPERSOON
      - GBAGEBOORTEJAAR
      - GBAGESLACHT

  INPATAB:
    description: Income panel table
    path_sav:
      2021: "G:/InkomenBestedingen/INPATAB/INPATAB2021V3.sav"
      2022: "G:/InkomenBestedingen/INPATAB/INPATAB2022V3.sav"
    path:
      2021: "G:/InkomenBestedingen/INPATAB/geconverteerde data/INPATAB2021V3.csv"
      2022: "G:/InkomenBestedingen/INPATAB/geconverteerde data/INPATAB2022V3.csv"
    columns: [RINPERSOONS, RINPERSOON, INPBELI]

  VSLPOSTCODEBUS:
    description: Current postcode-address BUS table
    path_sav: "G:/BouwenWonen/VSLPOSTCODEBUS/VSLPOSTCODEBUSV5.sav"
```

Each dataset should have `path_sav`. This is either the file you read
directly, or the SAV file used as the metadata source when you read a
converted file such as CSV.

Use `path` only when the file you read is different from the SAV file.
For example, `INPATAB` reads a CSV from `geconverteerde data/`, but
keeps `path_sav` so scripts can still look up the original SAV metadata.

Record known missing-value codes in `config_data.yml` when the analysis
depends on them. The R tutorial records the code for missing income under
`parameters` and shows how to apply it in the processing script or pass it
to the helper when reading a CSV.

## What Belongs In The Config

Good things to put in `config_data.yml`:

- CBS tables used by the project
- SAV paths and converted-data paths
- dataset years and file versions
- columns to read
- output paths
- project parameters such as cohort years or code lists
- lookup/reference files

Good things to keep in R or Python scripts:

- joins
- filters involving multiple columns
- recoding and cleaning logic
- missing-value replacement
- aggregations
- models and plots

The config records choices. The scripts do the work.

## Reading The Dataset Entry In R

The first processing script can read `config_data.yml` directly. The
important step is selecting one dataset entry under `datasets`.

```r
library(dplyr)

config <- yaml::read_yaml("config_data.yml", fileEncoding = "UTF-8")
year <- 2023

datasets <- config$datasets
dataset <- datasets$GBAPERSOONTAB
columns <- unlist(dataset$columns, use.names = FALSE)
read_path <- dataset$path_sav[[as.character(year)]]

data <- haven::read_sav(
  read_path,
  col_select = all_of(columns)
)
```

After that, keep the analysis logic in the script:

```r
params <- config$parameters
data <- data |>
  filter(RINPERSOONS == params$resident_value) |>
  filter(between(GBAGEBOORTEJAAR, params$birth_year_min, params$birth_year_max)) |>
  filter(GBAGESLACHT == params$female_value)

path_clean <- config$output_paths$cleaned_data
dir.create(dirname(path_clean), recursive = TRUE, showWarnings = FALSE)
arrow::write_parquet(data, path_clean)
```

The R tutorial expands this into a full workflow: it filters
`GBAPERSOONTAB`, combines it with two years of `INPATAB`, and writes a
cleaned output for later scripts:
[tutorial/workflow_R.html](tutorial/workflow_R.html).

## Reading The Dataset Entry In Python

Python follows the same pattern: load the YAML, select a dataset entry,
and read the file.

```python
from pathlib import Path

import polars as pl
import pyreadstat
import yaml

config = yaml.safe_load(Path("config_data.yml").read_text(encoding="utf-8"))
year = 2023

datasets = config["datasets"]
dataset = datasets["GBAPERSOONTAB"]
columns = dataset.get("columns")
read_path = dataset["path_sav"][year]

frame, _ = pyreadstat.read_sav(str(read_path), usecols=columns)
data = pl.from_pandas(frame)
```

Then apply project logic in Python:

```python
params = config["parameters"]
data = (
    data
    .filter(pl.col("RINPERSOONS") == params["resident_value"])
    .filter(pl.col("GBAGEBOORTEJAAR").is_between(
        params["birth_year_min"],
        params["birth_year_max"],
    ))
    .filter(pl.col("GBAGESLACHT") == params["female_value"])
)

path_clean = Path(config["output_paths"]["cleaned_data"])
path_clean.parent.mkdir(parents=True, exist_ok=True)
data.write_parquet(path_clean)
```

The Python tutorial expands this into a full workflow: it filters
`GBAPERSOONTAB`, combines it with two years of `INPATAB`, and writes a
cleaned output for later scripts:
[tutorial/workflow_python.html](tutorial/workflow_python.html).

## Dataset Field Reference

Every dataset entry must have:

| Field | Purpose |
|---|---|
| `path_sav` | SAV file used as the data source or metadata source |

Optional fields:

| Field | Purpose |
|---|---|
| `description` | Human-readable description of the dataset |
| `path` | A single read path or a dictionary of read paths keyed by year |
| `columns` | Columns to keep; omit to read all columns |

If `path` is omitted, read directly from `path_sav`.

Use `path` when a dataset is year-indexed and the read file is separate
from the SAV metadata file:

```yaml
INPATAB:
  path_sav:
    2021: "G:/InkomenBestedingen/INPATAB/INPATAB2021V3.sav"
    2022: "G:/InkomenBestedingen/INPATAB/INPATAB2022V3.sav"
  path:
    2021: "G:/InkomenBestedingen/INPATAB/geconverteerde data/INPATAB2021V3.csv"
    2022: "G:/InkomenBestedingen/INPATAB/geconverteerde data/INPATAB2022V3.csv"
  columns: [RINPERSOONS, RINPERSOON, INPBELI]
```

## Optional Helper Functions

The helper files are optional. They are useful for small repetitive
tasks, but they are intentionally not required for the workflow. You can
always read `config_data.yml` directly in ordinary R or Python.

The YAML helpers are read-only so they do not rewrite the file or change
its formatting. Path-version changes should be visible in a normal edit
to `config_data.yml`.

### R Helpers

```r
source("cbs.R")

config <- cbs_read_config("config_data.yml")
cbs_dataset_names(config)
cbs_dataset_path("GBAPERSOONTAB", config, year = 2023)
cbs_dataset_sav_path("GBAPERSOONTAB", config, year = 2023)
cbs_read_spss_metadata(config$datasets$INPATAB$path_sav[["2022"]])
```

Other R helper functions:

| Function | Purpose |
|---|---|
| `cbs_find_latest(folder, pattern)` | Find the highest-versioned readable file matching a pattern |
| `cbs_verify_paths(config_path)` | Check every declared path in the config |
| `cbs_read_spss_metadata(path)` | Read SAV schema and variable-specific missing-value rules |
| `cbs_read_from_config(name, config, year = NULL, ...)` | Read a dataset declared in the config |
| `cbs_read_dataset(...)` | Low-level reader for one SAV or CSV file |

The helper can also expose missing values explicitly declared in a SAV
file. For other missing-value codes, pass a rule from your YAML as shown
in the R tutorial.

```r
metadata <- cbs_read_spss_metadata(config$datasets$INPATAB$path_sav[["2022"]])
income <- cbs_read_from_config(
  "INPATAB",
  config,
  year = 2022,
  schema = metadata$schema,
  missing_values = metadata$missing_values
)
```

### Python Helpers

```python
import cbs

config = cbs.read_config("config_data.yml")
cbs.dataset_names(config)
cbs.dataset_path("GBAPERSOONTAB", config, year=2023)
cbs.dataset_sav_path("GBAPERSOONTAB", config, year=2023)
cbs.read_spss_metadata(config["datasets"]["INPATAB"]["path_sav"][2022])
```

Other Python helper functions:

| Function | Purpose |
|---|---|
| `cbs.find_latest(folder, pattern)` | Find the highest-versioned readable file matching a pattern |
| `cbs.verify_paths(config_path)` | Check every declared path in the config |
| `cbs.read_spss_metadata(path)` | Read SAV schema and variable-specific missing-value rules |
| `cbs.read_from_config(name, config, year=None, ...)` | Read a dataset declared in the config |
| `cbs.read_dataset(...)` | Low-level reader for one SAV or CSV file |

SPSS-derived schema and missing-value handling are optional and explicit:

```python
metadata = cbs.read_spss_metadata(config["datasets"]["INPATAB"]["path_sav"][2022])
income = cbs.read_from_config(
    "INPATAB",
    config,
    year=2022,
    schema=metadata["schema"],
    missing_values=metadata["missing_values"],
)
```

## Path Verification

CBS may replace a file version over time. To check whether every path in
the config is still valid, use the optional helper:

```r
source("cbs.R")
cbs_verify_paths("config_data.yml")
```

or:

```python
import cbs
cbs.verify_paths("config_data.yml")
```

The helper reports each path as:

| Status | Meaning |
|---|---|
| `OK` | The file exists and is readable |
| `DENIED` | The file exists, but you do not have read permission |
| `MISS` | The file does not exist |

For missing files, it searches the same folder for a newer version and
suggests a replacement when it can find one. It never edits the config
automatically.

## Reproducibility Caveats

This workflow documents which CBS files your scripts intend to read. It
does not freeze the contents of those files.

If CBS replaces `V2` with `V3` and you update the config, your script
will read the new file. The config is a record of intent, not a content
hash. If you need stronger guarantees, record file versions and run
dates in your project log.

This workflow also does not make restricted microdata open. It only
documents the paths, versions, columns, and parameters used in the
analysis.

## Contact

This project is developed and maintained by the [ODISSEI Social Data
Science (SoDa)](https://odissei-soda.nl/) team.

<img src="https://odissei-soda.nl/images/logos/soda_logo.svg" alt="SoDa logo" width="250px"/>

For questions about this repository, contact [soda@odissei-data.nl](mailto:soda@odissei-data.nl) or create an issue.
