import sys
from pathlib import Path
import pandas as pd

# Ensure the project root is on Python's path no matter how the script is run
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import duckdb
import config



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

# Create a mapping for category standardisation
CATEGORY_MAP = {
    "fiction": "Fiction",
    "non-fiction": "Non-fiction",
    "nonfiction": "Non-fiction",
    "non fiction": "Non-fiction",
    "children": "Children",
    "children's": "Children",
    "childrens": "Children",
    "film": "Film",
    "films": "Film",
    "reference": "Reference",
    "ref.": "Reference",
}

def map_category_values(df, column, mapping):
    """Trim, lowercase for matching, and map messy variants to clean standard names."""
    # First normalise slightly so the dictionary only needs lowercase keys
    cleaned = df[column].str.strip().str.lower()

    # Replace using the mapping; keep original (title-cased) if not in the dict
    df[column] = cleaned.map(mapping).fillna(cleaned.str.title())
    return df


# Helper function to save to duckdb 
def save_to_duckdb(con, df, table_name):
    con.register("tmp_df", df)
    try:
        con.execute(f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM tmp_df")
        print(f"Saved {len(df)} rows to table: {table_name}")
    finally:
        con.unregister("tmp_df")


# Build silver tables one by one, applying the relevant cleaning functions to each column. Save the cleaned data back to DuckDB.

def build_silver_branches(con):

    # Load bronze_branches table
    bronze_branches_df = con.execute("SELECT * FROM bronze_branches").fetchdf()
    # Drop Bronze metadata columns if they exist
    metadata_cols = ["_source_file", "_loaded_at"]
    bronze_branches_df = bronze_branches_df.drop(columns=metadata_cols, errors="ignore")

    # Apply cleaning functions to relevant columns
    bronze_branches_df = trim_whitespace(bronze_branches_df, "branch_id")
    bronze_branches_df = make_uppercase(bronze_branches_df, "branch_id")
    bronze_branches_df = trim_whitespace(bronze_branches_df, "branch_name")
    bronze_branches_df = trim_whitespace(bronze_branches_df, "area")

    #Verify no duplicates in branch_id
    bronze_branches_df = remove_duplicates(bronze_branches_df)

    # Save cleaned data to silver_branches table
    save_to_duckdb(con, bronze_branches_df, "silver_branches")

def build_silver_items(con):
    # Load bronze_items table
    bronze_items_df = con.execute("SELECT * FROM bronze_items").fetchdf()
    # Drop Bronze metadata columns if they exist
    metadata_cols = ["_source_file", "_loaded_at"]
    bronze_items_df = bronze_items_df.drop(columns=metadata_cols, errors="ignore")

    # Apply cleaning functions to relevant columns
    bronze_items_df = trim_whitespace(bronze_items_df, "item_id")
    bronze_items_df = make_uppercase(bronze_items_df, "item_id")
    bronze_items_df = trim_whitespace(bronze_items_df, "title")
    bronze_items_df = trim_whitespace(bronze_items_df, "item_type")
    bronze_items_df = map_category_values(bronze_items_df, "category", CATEGORY_MAP)
    bronze_items_df = clean_money_column(bronze_items_df, "replacement_cost")
    bronze_items_df = trim_whitespace(bronze_items_df, "home_branch_id")
    bronze_items_df = make_uppercase(bronze_items_df, "home_branch_id")
    # Verify no duplicates in item_id
    bronze_items_df = remove_duplicates(bronze_items_df)

    # Save cleaned data to silver_items table
    save_to_duckdb(con, bronze_items_df, "silver_items")



def save_to_duckdb(con, df, table_name):
    # Drop Bronze metadata columns if they exist
    metadata_cols = ["_source_file", "_loaded_at"]
    df = df.drop(columns=metadata_cols, errors="ignore")

    con.register("tmp_df", df)
    try:
        con.execute(f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM tmp_df")
        print(f"Saved {len(df)} rows to table: {table_name}")
    finally:
        con.unregister("tmp_df")



def main():
    con = duckdb.connect(str(config.DB_PATH))
    try:
        tables = con.execute("SHOW TABLES").fetchall()
        print("Connected! Existing tables:", [t[0] for t in tables])
        build_silver_branches(con)
        build_silver_items(con)
    finally:
        con.close()


if __name__ == "__main__":
    main()










