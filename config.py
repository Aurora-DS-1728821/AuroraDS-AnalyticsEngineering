from pathlib import Path

# Base paths
BASE_DIR = Path(__file__).resolve().parent
RAW_DATA_DIR = BASE_DIR / "data" / "raw"
DB_PATH = BASE_DIR / "data" / "db" / "pipeline.duckdb"
GOLD_EXPORT_DIR = BASE_DIR / "data" / "gold_exports"

# Mapping of Bronze table names -> raw CSV filenames
RAW_FILES = {
    "bronze_branches": "branches.csv",
    "bronze_items": "items.csv",
    "bronze_loans": "loans.csv",
    "bronze_members": "members.csv",
}
