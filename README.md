## Data Pipeline Overview (Medallion Architecture)

This project transforms raw library CSV data into cleaned, analytics-ready tables in DuckDB using a **Bronze → Silver → Gold** structure.

### Structure
- **Bronze:** Untouched raw CSVs loaded into DuckDB with metadata columns (`_source_file`, `_loaded_at`) for auditing.
- **Silver (`src/silver.py`):** Reads from Bronze, applies reusable pandas cleaning helpers, checks primary key integrity, drops metadata columns, and saves cleaned tables to DuckDB via `save_to_duckdb()`.
  - Built & verified: `silver_branches`, `silver_items`, `silver_members`
  - Next up: `silver_loans`
- **Gold:** *Planned* — analytics-ready aggregations and reporting tables.

### How to Run
Run the pipeline steps in order from the project root:

```bash
# 1. Load raw CSVs into Bronze tables
python -m src.bronze

# 2. Clean and build Silver tables
python -m src.silver