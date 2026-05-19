"""Generate synthetic CBS-like microdata for testing the Python pipeline.

Creates a mock G:/ drive layout under cbs_synthetic/ that mirrors real
CBS folders. Multiple versions are written for GBAPERSOONTAB so that
find_latest has something to choose between; only V3 is written for
INPATAB so verify_paths flags the V2 path in config_data.yml as MISS.
"""

from pathlib import Path

import pandas as pd
import pyreadstat

ROOT = Path(__file__).parent / "cbs_synthetic"

# A small synthetic population: 6 residents (R) + 2 non-residents (N).
# RINPERSOON has leading zeros — stored as strings to test that the
# helper preserves them through reads.
RINS = [
    "001234567", "001234568", "002345678", "003456789",
    "004567890", "005678901", "100000001", "100000002",
]
RINS_TYPE = ["R"] * 6 + ["N"] * 2


def gba_persons() -> pd.DataFrame:
    return pd.DataFrame({
        "RINPERSOONS": RINS_TYPE,
        "RINPERSOON": RINS,
        "GBAGEBOORTEJAAR": [1999, 2000, 2001, 2002, 2003, 2004, 2005, 1995],
        "GBAGEBOORTEMAAND": [1, 2, 3, 4, 5, 6, 7, 8],
        # CBS coding: 1 = man, 2 = woman.
        "GBAGESLACHT": [1, 2, 1, 2, 1, 2, 1, 2],
    })


def inpatab() -> pd.DataFrame:
    # 9_999_999_999 is the CBS sentinel for "missing" in income columns.
    return pd.DataFrame({
        "RINPERSOONS": RINS_TYPE,
        "RINPERSOON": RINS,
        "INPBELI": [25_000, 50_000, 75_000, 9_999_999_999, 100_000, 35_000, 9_999_999_999, 60_000],
    })


def vslpostcodebus() -> pd.DataFrame:
    return pd.DataFrame({
        "SOORTOBJECTNUMMER": ["W"] * 5,
        "RINOBJECTNUMMER": ["A0001", "A0002", "A0003", "A0004", "A0005"],
        "POSTCODENUM": [1011, 1012, 1013, 2511, 3511],
    })


def main() -> None:
    # GBAPERSOONTAB: V1 (older) and V2 (latest). find_latest must pick V2.
    gba_dir = ROOT / "Bevolking/GBAPERSOONTAB/2023"
    gba_dir.mkdir(parents=True, exist_ok=True)
    gba = gba_persons()
    pyreadstat.write_sav(gba, str(gba_dir / "GBAPERSOON2023TABV1.sav"))
    pyreadstat.write_sav(gba, str(gba_dir / "GBAPERSOON2023TABV2.sav"))

    # INPATAB: V3 of 2021 and 2022 CSVs exist (config points at V2 for
    # both, so verify_paths will flag them and suggest V3). A SAV
    # alongside acts as the metadata source for column types.
    inp_dir = ROOT / "InkomenBestedingen/INPATAB/geconverteerde data"
    inp_dir.mkdir(parents=True, exist_ok=True)
    inpatab().to_csv(inp_dir / "INPATAB2021V3.csv", index=False)
    inpatab().to_csv(inp_dir / "INPATAB2022V3.csv", index=False)
    sav_dir = ROOT / "InkomenBestedingen/INPATAB"
    sav_dir.mkdir(parents=True, exist_ok=True)
    missing_rules = {"INPBELI": [9_999_999_999.0]}
    pyreadstat.write_sav(
        inpatab(),
        str(sav_dir / "INPATAB2021V3.sav"),
        missing_ranges=missing_rules,
    )
    pyreadstat.write_sav(
        inpatab(),
        str(sav_dir / "INPATAB2022V3.sav"),
        missing_ranges=missing_rules,
    )

    # VSLPOSTCODEBUS: just V5.
    pcb_dir = ROOT / "BouwenWonen/VSLPOSTCODEBUS"
    pcb_dir.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_sav(vslpostcodebus(), str(pcb_dir / "VSLPOSTCODEBUSV5.sav"))

    print(f"Synthetic data ready under {ROOT.resolve()}")


if __name__ == "__main__":
    main()
