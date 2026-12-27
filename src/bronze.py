import duckdb
from datetime import datetime, timezone
import config

# This script loads raw CSV files into a DuckDB database as Bronze tables.
def load_bronze():
    # Ensure the database folder exists
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(config.DB_PATH))

    loaded_at = datetime.now(timezone.utc).isoformat()
    row_counts = {}

    for table_name, filename in config.RAW_FILES.items():
        file_path = config.RAW_DATA_DIR / filename
        if not file_path.exists():
            raise FileNotFoundError(f"Missing raw file: {file_path}")

        con.execute(f"""
            CREATE OR REPLACE TABLE {table_name} AS
            SELECT
                *,
                '{filename}' AS _source_file,
                '{loaded_at}' AS _loaded_at
            FROM read_csv_auto('{file_path.as_posix()}')
        """)

        count = con.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
        row_counts[table_name] = count
        print(f"Loaded {table_name}: {count} rows")

    con.close()
    return row_counts


if __name__ == "__main__":
    load_bronze()
