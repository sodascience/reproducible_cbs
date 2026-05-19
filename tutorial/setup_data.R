# Generate synthetic CBS-like microdata for testing the R pipeline.
# Mirrors setup_data.py — same data, written via haven::write_sav and
# readr::write_csv so the R qmd is self-contained.

library(haven)
library(readr)

ROOT <- "cbs_synthetic"

RINS <- c("001234567", "001234568", "002345678", "003456789",
          "004567890", "005678901", "100000001", "100000002")
RINS_TYPE <- c("R", "R", "R", "R", "R", "R", "N", "N")

gba_persons <- data.frame(
  RINPERSOONS      = RINS_TYPE,
  RINPERSOON       = RINS,
  GBAGEBOORTEJAAR  = c(1999, 2000, 2001, 2002, 2003, 2004, 2005, 1995),
  GBAGEBOORTEMAAND = c(1, 2, 3, 4, 5, 6, 7, 8),
  # CBS coding: 1 = man, 2 = woman.
  GBAGESLACHT      = c(1, 2, 1, 2, 1, 2, 1, 2),
  stringsAsFactors = FALSE
)

inpatab <- data.frame(
  RINPERSOONS = RINS_TYPE,
  RINPERSOON  = RINS,
  # 9_999_999_999 is the CBS sentinel for "missing" in income columns.
  INPBELI     = c(25000, 50000, 75000, 9999999999, 100000, 35000, 9999999999, 60000),
  stringsAsFactors = FALSE
)

inpatab_sav <- inpatab
inpatab_sav$INPBELI <- haven::labelled_spss(
  inpatab_sav$INPBELI,
  na_values = 9999999999
)

vslpostcodebus <- data.frame(
  SOORTOBJECTNUMMER = rep("W", 5),
  RINOBJECTNUMMER   = c("A0001", "A0002", "A0003", "A0004", "A0005"),
  POSTCODENUM       = c(1011, 1012, 1013, 2511, 3511),
  stringsAsFactors  = FALSE
)

# GBAPERSOONTAB: V1 (older) and V2 (latest). find_latest must pick V2.
gba_dir <- file.path(ROOT, "Bevolking/GBAPERSOONTAB/2023")
dir.create(gba_dir, recursive = TRUE, showWarnings = FALSE)
write_sav(gba_persons, file.path(gba_dir, "GBAPERSOON2023TABV1.sav"))
write_sav(gba_persons, file.path(gba_dir, "GBAPERSOON2023TABV2.sav"))

# INPATAB: V3 of 2021 and 2022 CSVs exist (config points at V2 for
# both, so verify_paths will flag them and suggest V3). A SAV alongside
# acts as the metadata source for column types.
inp_dir <- file.path(ROOT, "InkomenBestedingen/INPATAB/geconverteerde data")
dir.create(inp_dir, recursive = TRUE, showWarnings = FALSE)
write_csv(inpatab, file.path(inp_dir, "INPATAB2021V3.csv"))
write_csv(inpatab, file.path(inp_dir, "INPATAB2022V3.csv"))
sav_dir <- file.path(ROOT, "InkomenBestedingen/INPATAB")
dir.create(sav_dir, recursive = TRUE, showWarnings = FALSE)
write_sav(inpatab_sav, file.path(sav_dir, "INPATAB2021V3.sav"))
write_sav(inpatab_sav, file.path(sav_dir, "INPATAB2022V3.sav"))

# VSLPOSTCODEBUS: just V5.
pcb_dir <- file.path(ROOT, "BouwenWonen/VSLPOSTCODEBUS")
dir.create(pcb_dir, recursive = TRUE, showWarnings = FALSE)
write_sav(vslpostcodebus, file.path(pcb_dir, "VSLPOSTCODEBUSV5.sav"))

cat("Synthetic data ready under", normalizePath(ROOT), "\n")
