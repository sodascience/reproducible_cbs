#!/usr/bin/env Rscript

# Example: read a CBS GBA persons table, filter to residents in a target
# birth-year range, write the cleaned table to the path declared under
# `paths.cleaned_data` in the config.
#
# Workflow for a non-technical user:
#   1. Discover paths once with cbs_find_latest, then paste them into
#      config_data.yml under `datasets`. For example, in an R session:
#          source("cbs.R")
#          cbs_find_latest("G:/Bevolking/GBAPERSOONTAB/2023",
#                          "GBAPERSOON*TABV*.sav")
#   2. Periodically (or when something breaks), check whether every path
#      still exists:
#          source("cbs.R")
#          cbs_verify_paths("config_data.yml")
#      This prints OK/MISS for every dataset and suggests a newer version
#      for any file CBS replaced. Paste the suggestion into the config.
#   3. Run this script to load and process the data.
#
# Performance: this example uses dplyr, which most CBS users already
# have. For very large CBS files, consider data.table or polars (R
# bindings) - both faster, neither installed by default.

source("cbs.R")

CONFIG <- "config_data.yml"
config <- yaml::read_yaml(CONFIG, fileEncoding = "UTF-8")

# 1) Read GBA persons. cbs_read_from_config pulls the path, columns,
#    schema, missing_values, and missing_columns straight from the
#    config entry. RINPERSOON (and other known CBS identifiers) is
#    auto-coerced to string so leading zeros are preserved.
data <- cbs_read_from_config("GBAPERSOONTAB", config, year = 2023)

# 2) Apply project-specific filters. Parameters come from the config so a
#    collaborator reproduces the result by reading one file; the LOGIC
#    (which column, how filters combine) stays here in plain dplyr.
params <- config$parameters
data <- data |>
  filter(RINPERSOONS == params$resident_value) |>
  filter(between(GBAGEBOORTEJAAR, params$birth_year_min, params$birth_year_max))

# 3) Write the cleaned dataframe to the file declared in config. Other
#    scripts in the project read from the same path, so cleaned data has
#    one canonical location.
path_clean <- config$paths$cleaned_data
dir.create(dirname(path_clean), recursive = TRUE, showWarnings = FALSE)
if (tolower(tools::file_ext(path_clean)) == "parquet") {
  arrow::write_parquet(data, path_clean)
} else {
  readr::write_csv(data, path_clean)
}
message("Wrote ", nrow(data), " rows to ", path_clean)
