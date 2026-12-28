import sys
from pathlib import Path
import pandas as pd

# Ensure the project root is on Python's path no matter how the script is run
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import duckdb
import config

def main():
    con = duckdb.connect(str(config.DB_PATH))
    try:
        tables = con.execute("SHOW TABLES").fetchall()
        print("Connected! Existing tables:", [t[0] for t in tables])
    finally:
        con.close()


if __name__ == "__main__":
    main()


# Define small cleaning functions for each cleaning activity. These functions will be applied to the respective columns in the silver tables.

import pandas as pd

# Remove leading and trailing whitespace from string columns
def trim_whitespace(df, column):
    df[column] = df[column].str.strip()
    return df

# Make columns uppercase
def make_uppercase(df, column):
    df[column] = df[column].str.upper()
    return df

# Strip currency symbols/spaces (keeping decimals) and convert to float
def clean_money_column(df, column):
    "Strip currency symbols/spaces (keeping decimals) and convert to float."
    df[column] = df[column].astype(str).str.replace(r"[^0-9.\-]", "", regex=True)
    df[column] = pd.to_numeric(df[column], errors="coerce")
    return df

# Standardise date formats in a column, printing any values that fail to parse
def standardise_date_format(df, column):
    "Parse mixed date formats into datetime and print any values that fail."
    raw = df[column]
    parsed = pd.to_datetime(raw, format="mixed", dayfirst=True, errors="coerce")

    # Find rows that were NOT empty originally, but became NaT after parsing
    failed_mask = raw.notna() & raw.astype(str).str.strip().ne("") & parsed.isna()

    if failed_mask.any():
        failed_values = raw[failed_mask].unique().tolist()
        print(f"WARNING [{column}]: {failed_mask.sum()} value(s) became NaT -> {failed_values}")

    df[column] = parsed
    return df

#remove duplicates from a dataframe, keeping the first occurrence
def remove_duplicates(df):
    return df.drop_duplicates(keep="first")

# Standardise age bands by removing whitespace and keeping only digits, hyphens, and '+' (e.g., '65+').
def standardise_age_band(df, column):
    "Remove whitespace and keep only digits, hyphens, and '+' (e.g., '65+')."
    df[column] = df[column].str.replace(r"\s+", "", regex=True)
    df[column] = df[column].str.replace(r"[^0-9\-+]", "", regex=True)
    return df

# Standardise postcode formats by removing trailing spaces, add one space in the middle, and converting to uppercase.
def standardise_postcode(df, column):
    "Remove trailing spaces, add one space in the middle, and convert to uppercase."
    df[column] = df[column].str.replace(r"\s+", "", regex=True)
    df[column] = df[column].str[:3] + " " + df[column].str[3:]
    df[column] = df[column].str.upper()
    return df


# Standardise titles
def standardise_title_case(df, column):
    df[column] = df[column].str.strip().str.title()
    return df


# Helper function to save to duckdb 
def save_to_duckdb(con, df, table_name):
    con.register("tmp_df", df)
    try:
        con.execute(f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM tmp_df")
        print(f"Saved {len(df)} rows to table: {table_name}")
    finally:
        con.unregister("tmp_df")













