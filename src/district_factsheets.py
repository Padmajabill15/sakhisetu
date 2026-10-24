"""District-level maternal-health indicators from public NFHS-5 fact sheets (aggregate only).

Input: ``data/raw/factsheets/NFHS-5-Districts.csv`` — a CC BY 4.0 community extraction
(github.com/pratapvardhan/NFHS-5) of the official IIPS district fact sheets, with a provenance file.
Its author states that quality checks were minimal, so every output carries that caveat and the official
spot-check status from ``docs/district_spotcheck.md``.

These are survey estimates for districts. They describe populations, not individual women, and cannot be
used to train or validate an individual triage model.

Usage:  python -m src.district_factsheets      # writes data/processed/factsheets/maternal_indicators.csv
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import pandas as pd

from src import config

RAW_FILE = config.RAW_FACTSHEETS_DIR / "NFHS-5-Districts.csv"
PROCESSED_FILE = config.PROCESSED_FACTSHEETS_DIR / "maternal_indicators.csv"
SPOTCHECK_DOC = config.PROJECT_ROOT / "docs" / "district_spotcheck.md"
REQUIRED_COLUMNS = ["State", "State-Code", "District", "Indicator", "NFHS-5", "NFHS-4", "NFHS-5-note", "NFHS-4-note"]
# Maternal-health indicators, identified by their fact-sheet text after removing the leading number and
# footnote markers. Matching is exact; a missing indicator fails loudly instead of being guessed.
MATERNAL_INDICATORS = (
    "Women age 15-19 years who were already mothers or pregnant at the time of the survey (%)",
    "Mothers who had an antenatal check-up in the first trimester (%)",
    "Mothers who had at least 4 antenatal care visits (%)",
    "Mothers whose last birth was protected against neonatal tetanus (%)",
    "Mothers who consumed iron folic acid for 100 days or more when they were pregnant (%)",
    "Mothers who consumed iron folic acid for 180 days or more when they were pregnant (%)",
    "Registered pregnancies for which the mother received a Mother and Child Protection (MCP) card (%)",
    "Mothers who received postnatal care from a doctor/nurse/LHV/ANM/midwife/other health personnel within 2 days of delivery (%)",
    "Institutional births (%)",
    "Institutional births in public facility (%)",
    "Home births that were conducted by skilled health personnel (%)",
    "Births attended by skilled health personnel (%)",
    "Births delivered by caesarean section (%)",
    "Pregnant women age 15-49 years who are anaemic (<11.0 g/dl) (%)",
    "All women age 15-49 years who are anaemic (%)",
)
NOTE_LOW_PRECISION = "Based on 25-49 unweighted cases"
NOTE_SUPPRESSED = "Percentage not shown; based on fewer than 25 unweighted cases"
CAVEAT = (
    "Aggregate district survey estimates from NFHS-5 Phase 1 fact sheets (community CSV extraction, CC BY 4.0; "
    "author notes minimal quality checks). Not woman-level data; differences between districts are not causal and "
    "values based on 25-49 unweighted cases are imprecise."
)


class FactsheetDataError(RuntimeError):
    """The fact-sheet file is missing, changed or not in the expected shape."""


def clean_indicator(text: str) -> str:
    """'83. Pregnant women ... (<11.0 g/dl)22 (%)' -> 'Pregnant women ... (<11.0 g/dl) (%)'."""
    text = re.sub(r"^\s*\d+\.\s*", "", str(text)).strip()
    return re.sub(r"(?<=[A-Za-z)])\d{1,2}(?=\s*\(%\)\s*$|\s*$)", "", text).strip()


def _check_provenance(path: Path) -> dict[str, Any]:
    prov_path = path.with_name(path.name + ".provenance.json")
    if not prov_path.is_file():
        raise FactsheetDataError(f"Missing provenance record {prov_path.name}; refusing an unrecorded file.")
    record = json.loads(prov_path.read_text(encoding="utf-8"))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if record.get("sha256") != digest:
        raise FactsheetDataError(f"{path.name} does not match the checksum in {prov_path.name}.")
    return record


def spotcheck_status(doc: Path = SPOTCHECK_DOC) -> str:
    """Return the status line recorded in the spot-check document (or PENDING)."""
    if doc.is_file():
        for line in doc.read_text(encoding="utf-8").splitlines():
            if line.lower().startswith("**status:"):
                return line.strip("* ").split(":", 1)[1].strip(" *")
    return "PENDING"


def build_maternal_table(path: Path = RAW_FILE) -> tuple[pd.DataFrame, dict[str, Any]]:
    if not path.is_file():
        raise FactsheetDataError(f"{path} not found. See docs/district_spotcheck.md for the source.")
    provenance = _check_provenance(path)
    frame = pd.read_csv(path)
    if list(frame.columns) != REQUIRED_COLUMNS:
        raise FactsheetDataError(f"Unexpected columns {list(frame.columns)}; expected {REQUIRED_COLUMNS}.")
    frame["indicator"] = frame["Indicator"].map(clean_indicator)
    missing = [name for name in MATERNAL_INDICATORS if name not in set(frame["indicator"])]
    if missing:
        raise FactsheetDataError("Indicators not found (no guessing): " + "; ".join(missing))
    table = frame[frame["indicator"].isin(MATERNAL_INDICATORS)].copy()
    duplicated = table.duplicated(["State", "District", "indicator"]).sum()
    if duplicated:
        raise FactsheetDataError(f"{int(duplicated)} duplicate state/district/indicator rows.")
    for column in ("NFHS-5", "NFHS-4"):
        table[column] = pd.to_numeric(table[column], errors="coerce")
    note5 = table["NFHS-5-note"].fillna("")
    unknown_notes = sorted(set(note5) - {"", NOTE_LOW_PRECISION, NOTE_SUPPRESSED})
    if unknown_notes:
        raise FactsheetDataError(f"Unrecognised NFHS-5 notes: {unknown_notes}")
    table["nfhs5_low_precision"] = note5.eq(NOTE_LOW_PRECISION)
    table["nfhs5_suppressed"] = note5.eq(NOTE_SUPPRESSED)
    table.loc[table["nfhs5_suppressed"], "NFHS-5"] = float("nan")  # never show a suppressed value
    bad_range = table["NFHS-5"].notna() & ~table["NFHS-5"].between(0, 100)
    if bad_range.any():
        raise FactsheetDataError(f"{int(bad_range.sum())} percentage values outside 0-100.")
    out = table.rename(columns={"State": "state", "State-Code": "state_code", "District": "district",
                                "NFHS-5": "nfhs5", "NFHS-4": "nfhs4"})[
        ["state", "state_code", "district", "indicator", "nfhs5", "nfhs4", "nfhs5_low_precision", "nfhs5_suppressed"]
    ].sort_values(["indicator", "state", "district"]).reset_index(drop=True)
    meta = {
        "source": provenance,
        "rows": len(out),
        "districts": int(out.groupby(["state", "district"]).ngroups),
        "states": int(out["state"].nunique()),
        "indicators": list(MATERNAL_INDICATORS),
        "suppressed_values": int(out["nfhs5_suppressed"].sum()),
        "low_precision_values": int(out["nfhs5_low_precision"].sum()),
        "spot_check": spotcheck_status(),
        "caveat": CAVEAT,
    }
    return out, meta


def write_processed(path: Path = RAW_FILE, destination: Path = PROCESSED_FILE) -> dict[str, Any]:
    table, meta = build_maternal_table(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(destination, index=False)
    meta["processed_sha256"] = hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_name(destination.name + ".meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return meta


def load_processed(destination: Path = PROCESSED_FILE) -> tuple[pd.DataFrame | None, dict | None]:
    """For the dashboard: the processed table only if its metadata checksum matches."""
    meta_path = destination.with_name(destination.name + ".meta.json")
    if not (destination.is_file() and meta_path.is_file()):
        return None, None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, None
    if hashlib.sha256(destination.read_bytes()).hexdigest() != meta.get("processed_sha256"):
        return None, None
    meta["spot_check"] = spotcheck_status()  # always the current recorded status
    return pd.read_csv(destination), meta


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args(argv)
    try:
        meta = write_processed()
    except FactsheetDataError as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 2
    print(f"{meta['rows']} rows: {len(meta['indicators'])} maternal indicators x {meta['districts']} districts in {meta['states']} states/UTs")
    print(f"Suppressed values {meta['suppressed_values']}, low-precision values {meta['low_precision_values']}; spot check: {meta['spot_check']}")
    print(f"Written: {PROCESSED_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
