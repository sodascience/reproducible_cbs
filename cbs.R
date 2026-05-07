# Tiny helper for CBS microdata.
#
# Public API:
#   cbs_find_latest(folder, pattern)
#   cbs_verify_paths(config_path)
#   cbs_read_from_config(name, config, year)
#   cbs_read_dataset(path, ...)
#
# Sourced by process_example.R. Loads dplyr (so callers can use tidyverse
# verbs); other packages (yaml, haven, readr, tidyselect) are called via
# `pkg::fn`.

library(dplyr)

#' Highest-versioned file in `folder` matching glob `pattern`. Use this
#' to discover paths to paste into the config.
#'
#' Raises an error if nothing matches, or a separate error if the latest
#' match exists but isn't readable. CBS file access is granted at the
#' folder level, so checking just the latest is enough to diagnose
#' access problems.
cbs_find_latest <- function(folder, pattern) {
  matches <- list.files(folder, pattern = glob2rx(pattern),
                        full.names = TRUE, ignore.case = TRUE)
  matches <- matches[!file.info(matches)$isdir]
  if (length(matches) == 0) stop("No files match '", pattern, "' in ", folder, call. = FALSE)
  ordered <- order(vapply(matches, .cbs_version, integer(1)), tolower(basename(matches)))
  latest <- matches[ordered][length(matches)]
  if (!.cbs_can_read(latest)) {
    stop("No read permission for ", latest, call. = FALSE)
  }
  latest
}

#' Check every dataset path in the config (read paths and `path_sav`).
#' Flags three conditions per file:
#'   OK     -- file exists and is readable
#'   DENIED -- file exists but you have no read permission
#'   MISS   -- file does not exist (a newer version is suggested if found)
#' Prints a report; does not modify the config.
cbs_verify_paths <- function(config_path) {
  config <- yaml::read_yaml(config_path, fileEncoding = "UTF-8")
  for (name in names(config[["datasets"]])) {
    dataset <- config[["datasets"]][[name]]
    for (entry in .cbs_dataset_paths(name, dataset)) {
      if (file.exists(entry$path)) {
        if (.cbs_can_read(entry$path)) {
          message("  OK      ", entry$label)
        } else {
          message("  DENIED  ", entry$label, ": ", entry$path, "  (no read permission)")
        }
        next
      }
      pattern <- gsub("V[0-9]+", "V*", basename(entry$path), ignore.case = TRUE)
      suggestion <- tryCatch(cbs_find_latest(dirname(entry$path), pattern),
                             error = function(e) NULL)
      if (!is.null(suggestion)) {
        message("  MISS    ", entry$label, ": ", entry$path)
        message("          suggested: ", suggestion)
      } else {
        message("  MISS    ", entry$label, ": ", entry$path, "  (no replacement found)")
      }
    }
  }
  invisible(NULL)
}

#' Read a dataset declared in `config` by name.
#'
#' The dataset entry must include `path_sav:` -- the SAV file used to
#' look up column types. The actual file read is determined by `path:`
#' (year-less) or `paths:` (year-indexed). Year-indexed datasets
#' require `year = ...`.
#'
#' `config` is the loaded YAML list -- load it with `yaml::read_yaml`
#' in your script and pass it in.
cbs_read_from_config <- function(name, config, year = NULL) {
  dataset <- config[["datasets"]][[name]]
  if (is.null(dataset[["path_sav"]])) {
    stop("Dataset '", name, "' is missing required `path_sav:`", call. = FALSE)
  }
  sav_full <- .cbs_resolve(.cbs_sav_for_year(name, dataset, year))
  schema <- .cbs_sav_schema(sav_full)

  rel <- .cbs_path_for_year(name, dataset, year)
  cbs_read_dataset(
    .cbs_resolve(rel),
    columns = unlist(dataset[["columns"]]),
    schema = schema,
    missing_values = unlist(dataset[["missing_values"]]),
    missing_columns = unlist(dataset[["missing_columns"]])
  )
}

#' Read a CBS SAV or CSV file by full path.
#'
#' columns: optional character vector of columns to keep. Omit to load
#'   every column.
#' schema: optional empty tibble (typically from `.cbs_sav_schema`)
#'   whose column classes are applied when reading CSV -- preserves
#'   leading zeros on CBS identifiers and the right numeric width on
#'   income columns. Ignored for SAV (the file has its own metadata).
#'   Use `cbs_read_from_config` to derive this automatically from the
#'   dataset's `path_sav` SAV file.
#' missing_values: numeric vector of sentinel codes to replace with NA.
#' missing_columns: optional vector of columns to limit the replacement
#'   to. Omit to apply across every numeric column.
cbs_read_dataset <- function(path, columns = NULL, schema = NULL,
                             missing_values = NULL, missing_columns = NULL) {
  ext <- tolower(tools::file_ext(path))
  data <- switch(
    ext,
    sav = if (is.null(columns)) haven::read_sav(path)
          else haven::read_sav(path, col_select = tidyselect::all_of(columns)),
    csv = .cbs_read_csv(path, columns, schema),
    stop("Unsupported file extension '", ext, "' for ", path, call. = FALSE)
  )
  .cbs_apply_missing(data, missing_values, missing_columns)
}

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

# Read a CSV using a SAV-derived schema (empty tibble) for column types,
# so leading zeros on identifiers and numeric widths survive parsing.
.cbs_read_csv <- function(path, columns, schema) {
  col_types <- if (!is.null(schema)) {
    parts <- lapply(schema, .cbs_class_to_col)
    do.call(readr::cols, c(list(.default = readr::col_guess()), parts))
  } else NULL
  if (is.null(columns)) {
    readr::read_csv(path, col_types = col_types, show_col_types = FALSE)
  } else {
    readr::read_csv(path, col_select = tidyselect::all_of(columns),
                    col_types = col_types, show_col_types = FALSE)
  }
}

# Empty tibble with column classes from a SAV file's metadata.
.cbs_sav_schema <- function(sav_path) {
  haven::read_sav(sav_path, n_max = 0)
}

# Map an R class to a readr column type.
.cbs_class_to_col <- function(x) {
  if (is.character(x))     readr::col_character()
  else if (is.logical(x))  readr::col_logical()
  else if (inherits(x, "Date")) readr::col_date()
  else if (is.numeric(x))  readr::col_double()
  else                     readr::col_guess()
}

# Pick the SAV metadata path for a given year. `path_sav` may be a
# single string (used for any year) or a list keyed by year.
.cbs_sav_for_year <- function(name, dataset, year) {
  sav <- dataset[["path_sav"]]
  if (is.list(sav)) {
    return(.cbs_pick_year(name, sav, year, "path_sav"))
  }
  sav
}

# Replace sentinel missing values with NA across either a user-supplied
# subset of columns or every numeric column.
.cbs_apply_missing <- function(data, missing_values, missing_columns) {
  if (is.null(missing_values) || length(missing_values) == 0) return(data)
  mv <- unlist(missing_values)
  if (!is.null(missing_columns)) {
    data |> mutate(across(any_of(unlist(missing_columns)),
                          \(x) if_else(x %in% mv, NA_real_, x)))
  } else {
    data |> mutate(across(where(is.numeric),
                          \(x) if_else(x %in% mv, NA_real_, x)))
  }
}

# Return the config path exactly as declared.
.cbs_resolve <- function(path) {
  path
}

# Pick the read path. Falls back to `path_sav` if neither `path` nor
# `paths` is set (typical for SAV-only datasets).
.cbs_path_for_year <- function(name, dataset, year) {
  if (!is.null(dataset[["paths"]])) {
    return(.cbs_pick_year(name, dataset[["paths"]], year, "paths"))
  }
  if (!is.null(dataset[["path"]])) {
    if (!is.null(year)) stop("Dataset '", name, "' has a single `path:` ",
                             "(no year); drop year= or convert to a `paths:` dict",
                             call. = FALSE)
    return(dataset[["path"]])
  }
  .cbs_sav_for_year(name, dataset, year)
}

.cbs_pick_year <- function(name, mapping, year, field) {
  years <- names(mapping)
  if (is.null(year)) stop("Dataset '", name, "'.", field,
                          " is year-indexed (", paste(years, collapse = ", "),
                          "); pass year = ...", call. = FALSE)
  key <- as.character(year)
  if (!(key %in% years)) stop("Year ", year, " not in '", name, "'.", field,
                              " (", paste(years, collapse = ", "), ")",
                              call. = FALSE)
  mapping[[key]]
}

# Yield list(list(label, path), ...) for each path verify_paths should
# check. The "(sav)" suffix only appears when path_sav is a separate
# file from the read path.
.cbs_dataset_paths <- function(name, dataset) {
  paths_dict <- dataset[["paths"]]
  path_one <- dataset[["path"]]
  sav <- dataset[["path_sav"]]
  paths <- list()
  seen <- character(0)
  has_read_paths <- !is.null(paths_dict) || !is.null(path_one)
  if (!is.null(paths_dict)) {
    for (y in names(paths_dict)) {
      full <- .cbs_resolve(paths_dict[[y]])
      paths[[length(paths) + 1]] <- list(label = paste0(name, "[", y, "]"), path = full)
      seen <- c(seen, full)
    }
  } else if (!is.null(path_one)) {
    full <- .cbs_resolve(path_one)
    paths[[length(paths) + 1]] <- list(label = name, path = full)
    seen <- c(seen, full)
  }
  suffix <- if (has_read_paths) " (sav)" else ""
  if (is.list(sav)) {
    for (y in names(sav)) {
      full <- .cbs_resolve(sav[[y]])
      if (!(full %in% seen)) {
        paths[[length(paths) + 1]] <- list(
          label = paste0(name, "[", y, "]", suffix), path = full
        )
        seen <- c(seen, full)
      }
    }
  } else if (!is.null(sav)) {
    full <- .cbs_resolve(sav)
    if (!(full %in% seen)) {
      paths[[length(paths) + 1]] <- list(label = paste0(name, suffix), path = full)
    }
  }
  paths
}

.cbs_can_read <- function(path) {
  con <- try(suppressWarnings(file(path, "rb")), silent = TRUE)
  if (inherits(con, "try-error")) return(FALSE)
  on.exit(close(con))
  identical(summary(con)[["can read"]], "yes")
}

.cbs_version <- function(path) {
  hits <- regmatches(basename(path), regexec("V([0-9]+)", basename(path), ignore.case = TRUE))[[1]]
  if (length(hits) < 2) -1L else as.integer(hits[2])
}
