import sys
import subprocess
import duckdb

import sys
from pathlib import Path
import pandas as pd

# Ensure the project root is on Python's path no matter how the script is run
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
# Import your Bronze/Silver/Gold build functions (adjust module names to match yours)
from bronze import load_bronze
from silver import (
    build_silver_branches,
    build_silver_items,
    build_silver_members,
    build_silver_loans,
)
from gold import (
    build_gold_loans,
    build_gold_branch_demand_monthly,
    build_gold_collection_utilisation,
    build_gold_branch_stock_turnover,
    build_gold_member_engagement,
    build_gold_overdue_and_risk,
)


def run_tests():
    """Run pytest after closing the DuckDB connection so there is no file lock."""
    print("\n--- Running pytest suite ---")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-v"],
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"Pipeline tests failed (exit code {result.returncode})")


def main():
    print(f"Connecting to DuckDB at: {config.DB_PATH}")
    con = duckdb.connect(str(config.DB_PATH))

    try:
        # 1. Bronze layer (raw ingestion)
        print("\n--- Building Bronze layer ---")
        load_bronze()

        # 2. Silver layer (cleaned & validated)
        print("\n--- Building Silver layer ---")
        build_silver_branches(con)
        build_silver_items(con)
        build_silver_members(con)
        build_silver_loans(con)

        # 3. Gold layer (enriched fact table + 5 summary marts)
        print("\n--- Building Gold layer ---")
        build_gold_loans(con)
        build_gold_branch_demand_monthly(con)
        build_gold_collection_utilisation(con)
        build_gold_branch_stock_turnover(con)
        build_gold_member_engagement(con)
        build_gold_overdue_and_risk(con)

        tables = [t[0] for t in con.execute("SHOW TABLES").fetchall()]
        print("\nPipeline build complete. Tables in DB:", tables)

    finally:
        # Always close the connection before pytest opens it read-only
        con.close()

    # 4. Data quality, reconciliation & integration tests
    run_tests()


if __name__ == "__main__":
    main()
