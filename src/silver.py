# ============================================================
# 1. IMPORTS & CONFIG
# ============================================================

import sys
from pathlib import Path

# Ensure the project root is on Python's path no matter how the script is run
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


import pandas as pd
import subprocess
import duckdb
import config

# ============================================================
# 2. WRITE HELPER FUNCTIONS
# ============================================================

# Define small cleaning functions for each cleaning activity. 
# These functions will be applied to the respective columns in the silver tables.

# Helper function to save a DataFrame to DuckDB, dropping Bronze metadata columns if they exist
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
    """Parse ISO, UK slash, and UK text dates explicitly without swapping day/month."""
    raw = df[column].astype("string").str.strip()

    parsed = pd.to_datetime(raw, format="%Y-%m-%d", errors="coerce")
    parsed = parsed.fillna(pd.to_datetime(raw, format="%d/%m/%Y", errors="coerce"))
    parsed = parsed.fillna(pd.to_datetime(raw, format="%d %b %Y", errors="coerce"))

    failed_mask = raw.notna() & raw.ne("") & parsed.isna()
    if failed_mask.any():
        failed_values = raw[failed_mask].unique().tolist()
        print(f"WARNING [{column}]: {failed_mask.sum()} value(s) became NaT -> {failed_values}")

    df[column] = parsed
    return df


#remove duplicates from a dataframe, keeping the first occurrence
def remove_duplicates(df):
    return df.drop_duplicates(keep="first")


# Standardise postcode formats by removing trailing spaces, add one space in the middle, and converting to uppercase.
def standardise_postcode(df, column):
    "Remove trailing spaces, add one space in the middle, and convert to uppercase."
    df[column] = df[column].str.replace(r"\s+", "", regex=True)
    df[column] = df[column].str[:3] + " " + df[column].str[3:]
    df[column] = df[column].str.upper()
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

# Create map for age bands standardisation
AGE_BAND_MAP = {
    "under 12": "Under 12",
    "<12": "Under 12",
    "12-17": "12-17",
    "12 - 17": "12-17",
    "12 to 17": "12-17",
    "18-34": "18-34",
    "18 - 34": "18-34",
    "18 to 34": "18-34",
    "35-59": "35-59",
    "35 - 59": "35-59",
    "35 to 59": "35-59",
    "60+": "60+",
    "60 plus": "60+",
}

# General helper function to map values in a column based on a provided mapping dictionary. It trims whitespace, converts to lowercase for matching, and maps messy variants to clean standard names. If a value is not found in the mapping, it retains the original value (title-cased).
def map_values(df, column, mapping):
    """Trim, lowercase for matching, and map messy variants to clean standard names."""
    # First normalise slightly so the dictionary only needs lowercase keys
    cleaned = df[column].str.strip().str.lower()

    # Replace using the mapping; keep original (title-cased) if not in the dict
    df[column] = cleaned.map(mapping).fillna(cleaned.str.title())
    return df

# Helper function to flag sign-entry typos and convert negative fines to positive values.

def fix_negative_fines(df, column="fine_charged"):
    """Flag sign-entry typos and convert negative fines to positive values."""
    df["was_negative_fine"] = df[column] < 0
    df[column] = df[column].abs()
    return df


# Helper function to save to duckdb 
def save_to_duckdb(con, df, table_name):
    con.register("tmp_df", df)
    try:
        con.execute(f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM tmp_df")
        print(f"Saved {len(df)} rows to table: {table_name}")
    finally:
        con.unregister("tmp_df")


# Helper function to run pytest tests and raise an error if any tests fail.
def run_tests():
    result = subprocess.run([sys.executable, "-m", "pytest", "-q"])
    if result.returncode != 0:
        raise RuntimeError("Data quality tests failed!")


# ============================================================
# 3. BUILD SILVER TABLES
# ============================================================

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
    bronze_items_df = map_values(bronze_items_df, "category", CATEGORY_MAP)
    bronze_items_df = clean_money_column(bronze_items_df, "replacement_cost")
    bronze_items_df = trim_whitespace(bronze_items_df, "home_branch_id")
    bronze_items_df = make_uppercase(bronze_items_df, "home_branch_id")
    # Verify no duplicates in item_id
    bronze_items_df = remove_duplicates(bronze_items_df)

    # Save cleaned data to silver_items table
    save_to_duckdb(con, bronze_items_df, "silver_items")


def build_silver_members(con):
    # Load bronze_members table
    bronze_members_df = con.execute("SELECT * FROM bronze_members").fetchdf()
    # Drop Bronze metadata columns if they exist
    metadata_cols = ["_source_file", "_loaded_at"]
    bronze_members_df = bronze_members_df.drop(columns=metadata_cols, errors="ignore")

    # Apply cleaning functions to relevant columns
    bronze_members_df = trim_whitespace(bronze_members_df, "member_id")
    bronze_members_df = make_uppercase(bronze_members_df, "member_id")
    bronze_members_df = standardise_date_format(bronze_members_df, "join_date")
    bronze_members_df = map_values(bronze_members_df, "age_band", AGE_BAND_MAP)
    bronze_members_df = trim_whitespace(bronze_members_df, "membership_type")
    bronze_members_df = trim_whitespace(bronze_members_df, "home_branch_id")
    bronze_members_df = make_uppercase(bronze_members_df, "home_branch_id")
    bronze_members_df = standardise_postcode(bronze_members_df, "postcode")

    # Verify no duplicates in member_id
    bronze_members_df = remove_duplicates(bronze_members_df)

    # Save cleaned data to silver_members table
    save_to_duckdb(con, bronze_members_df, "silver_members")



def build_silver_loans(con):
    # Load bronze_loans table
    bronze_loans_df = con.execute("SELECT * FROM bronze_loans").fetchdf()
    # Drop Bronze metadata columns if they exist
    metadata_cols = ["_source_file", "_loaded_at"]
    bronze_loans_df = bronze_loans_df.drop(columns=metadata_cols, errors="ignore")

    # Apply cleaning functions to relevant columns
    bronze_loans_df = trim_whitespace(bronze_loans_df, "loan_id")
    bronze_loans_df = make_uppercase(bronze_loans_df, "loan_id")
    bronze_loans_df = trim_whitespace(bronze_loans_df, "item_id")
    bronze_loans_df = make_uppercase(bronze_loans_df, "item_id")
    bronze_loans_df = trim_whitespace(bronze_loans_df, "member_id")
    bronze_loans_df = make_uppercase(bronze_loans_df, "member_id")
    bronze_loans_df = trim_whitespace(bronze_loans_df, "branch_id")
    bronze_loans_df = make_uppercase(bronze_loans_df, "branch_id")
    bronze_loans_df = standardise_date_format(bronze_loans_df, "loan_date")
    bronze_loans_df = standardise_date_format(bronze_loans_df, "return_date")
    bronze_loans_df = standardise_date_format(bronze_loans_df, "due_date")
    bronze_loans_df = clean_money_column(bronze_loans_df, "fine_charged")
    bronze_loans_df = fix_negative_fines(bronze_loans_df, "fine_charged")

    # Verify no duplicates in loan_id
    bronze_loans_df = remove_duplicates(bronze_loans_df)

    # Flag impossible return dates (e.g., L004353 where return_date < loan_date)
    bronze_loans_df["invalid_return_date"] = (
        bronze_loans_df["return_date"].notna() & (bronze_loans_df["return_date"] < bronze_loans_df["loan_date"])
    )

    # Impute fine_charged = 0.00 ONLY for valid on-time returns
    #    (supported by 4,409 / 4,409 valid on-time records in the data)
    impute_mask = (
        bronze_loans_df["return_date"].notna()
        & (~bronze_loans_df["invalid_return_date"])
        & (bronze_loans_df["return_date"] <= bronze_loans_df["due_date"])
        & bronze_loans_df["fine_charged"].isna()
    )
    bronze_loans_df["fine_imputed"] = impute_mask
    bronze_loans_df.loc[impute_mask, "fine_charged"] = 0.00


    # Save cleaned data to silver_loans table
    save_to_duckdb(con, bronze_loans_df, "silver_loans")


# ============================================================
# 4. MAIN FUNCTION
# ============================================================

def main():
    con = duckdb.connect(str(config.DB_PATH))
    try:
        tables = con.execute("SHOW TABLES").fetchall()
        print("Connected! Existing tables:", [t[0] for t in tables])
        build_silver_branches(con)
        build_silver_items(con)
        build_silver_members(con)
        build_silver_loans(con)
        
    finally:
        con.close()
    run_tests()

        


if __name__ == "__main__":
    main()










