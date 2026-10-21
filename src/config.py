"""Project paths rooted at this repository, not at a machine-specific location."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
REPORTS_DIR = PROJECT_ROOT / "reports"
RAW_DOCS_DIR = RAW_DATA_DIR / "docs"
RAW_FACTSHEETS_DIR = RAW_DATA_DIR / "factsheets"
RAW_INDIVIDUAL_DIR = RAW_DATA_DIR / "individual"
PROCESSED_FACTSHEETS_DIR = PROCESSED_DATA_DIR / "factsheets"
DATABASE_PATH = PROCESSED_DATA_DIR / "sakhisetu.duckdb"
