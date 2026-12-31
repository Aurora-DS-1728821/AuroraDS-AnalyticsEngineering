# ============================================================
# 1. IMPORTS & CONFIG
# ============================================================
import pandas as pd
import pytest
import duckdb
from pathlib import Path


@pytest.fixture
def con():
    # Update the path to match your DuckDB database file
    conn = duckdb.connect(str("data/db/pipeline.duckdb"), read_only=True)
    yield conn
    conn.close()


from src.silver import (
    CATEGORY_MAP,
    AGE_BAND_MAP,
    clean_money_column,
    fix_negative_fines,
    map_values,
    standardise_date_format,
    trim_whitespace,
    make_uppercase,
    standardise_postcode,
)

# ============================================================
# 2. DEFINE UNIT TESTS 
# ============================================================


def test_standardise_date_format():
    df = pd.DataFrame({
        "date": ["2019-01-03", "03/01/2019", "03 Jan 2019", None]
    })

    result = standardise_date_format(df.copy(), "date")
    expected = pd.Timestamp("2019-01-03")

    # All three non-null formats should parse to 3 January 2019 (not 1 March)
    assert result.loc[0, "date"] == expected
    assert result.loc[1, "date"] == expected
    assert result.loc[2, "date"] == expected
    assert pd.isna(result.loc[3, "date"])

def test_map_age_band_values():
    df = pd.DataFrame({
        "age_band": ["<12", "Under 12", "12 to 17", "18 - 34", "35 to 59", "60 plus", None]
    })

    result = map_values(df.copy(), "age_band", AGE_BAND_MAP)

    assert result["age_band"].iloc[:6].tolist() == [
        "Under 12",
        "Under 12",
        "12-17",
        "18-34",
        "35-59",
        "60+",
    ]
    assert pd.isna(result.loc[6, "age_band"])


def test_format_postcode():
    df = pd.DataFrame({
        "postcode": ["  zz99fn ", "zz1 2ab", "ZZ3 4CD", None]
    })

    # Replace `format_postcode` with your actual helper name
    result = standardise_postcode(df.copy(), "postcode")

    assert result["postcode"].iloc[:3].tolist() == ["ZZ9 9FN", "ZZ1 2AB", "ZZ3 4CD"]
    assert pd.isna(result.loc[3, "postcode"])


def test_trim_and_uppercase():
    df = pd.DataFrame({
        "id": ["  b01 ", "b02", "  B03", None]
    })

    # Replace with your actual helper name(s)
    result = trim_whitespace(df.copy(), "id")
    result = make_uppercase(result, "id")

    assert result["id"].iloc[:3].tolist() == ["B01", "B02", "B03"]
    assert pd.isna(result.loc[3, "id"])



def test_map_category_values():
    df = pd.DataFrame({
        "category": ["  nonfiction ", "Ref.", "Children's", "FICTION", "Films"]
    })

    result = map_values(df.copy(), "category", CATEGORY_MAP)

    assert result["category"].tolist() == [
        "Non-fiction",
        "Reference",
        "Children",
        "Fiction",
        "Film",
    ]


def test_clean_money_column():
    df = pd.DataFrame({
        "cost": ["£8.30", "11.67", " £0.00 ", None]
    })

    result = clean_money_column(df.copy(), "cost")

    assert result.loc[0, "cost"] == pytest.approx(8.30)
    assert result.loc[1, "cost"] == pytest.approx(11.67)
    assert result.loc[2, "cost"] == pytest.approx(0.00)
    assert pd.isna(result.loc[3, "cost"])


def test_fix_negative_fines():
    df = pd.DataFrame({
        "fine_charged": [-1.40, 0.20, 0.00, None]
    })

    result = fix_negative_fines(df.copy(), "fine_charged")

    assert result.loc[0, "fine_charged"] == pytest.approx(1.40)
    assert result.loc[0, "was_negative_fine"] == True

    assert result.loc[1, "fine_charged"] == pytest.approx(0.20)
    assert result.loc[1, "was_negative_fine"] == False

    assert result.loc[2, "fine_charged"] == pytest.approx(0.00)
    assert result.loc[2, "was_negative_fine"] == False

    assert pd.isna(result.loc[3, "fine_charged"])

def test_invalid_return_dates_flagged(con):
    df = con.execute("SELECT * FROM silver_loans").fetchdf()

    unflagged = df[
        df["return_date"].notna()
        & (df["return_date"] < df["loan_date"])
        & (~df["invalid_return_date"])
    ]
    assert len(unflagged) == 0, f"Found {len(unflagged)} unflagged invalid return_date rows"


def test_fine_imputed(con):
    df = con.execute("SELECT * FROM silver_loans").fetchdf()

    imputed = df[df["fine_imputed"]]
    bad_imputations = imputed[
        (imputed["fine_charged"] != 0.00)
        | imputed["fine_charged"].isna()
        | imputed["return_date"].isna()
        | imputed["invalid_return_date"]
        | (imputed["return_date"] > imputed["due_date"])
    ]
    assert len(bad_imputations) == 0, f"Found {len(bad_imputations)} incorrectly imputed fine rows"


def test_no_unimputed_missing_fines_on_time_returns(con):
    df = con.execute("SELECT * FROM silver_loans").fetchdf()

    leftover_nulls = df[
        df["return_date"].notna()
        & (~df["invalid_return_date"])
        & (df["return_date"] <= df["due_date"])
        & df["fine_charged"].isna()
    ]
    assert len(leftover_nulls) == 0, (
        f"Found {len(leftover_nulls)} valid on-time returns with NULL fine_charged"
    )


# ---------------------------------------------------------
# 3. SILVER TABLES DATA QUALITY TESTS
# ---------------------------------------------------------
def test_silver_primary_keys_unique_and_not_null(con):
    pk_map = {
        "silver_branches": "branch_id",
        "silver_items": "item_id",
        "silver_members": "member_id",
        "silver_loans": "loan_id",
    }
    for table, pk in pk_map.items():
        df = con.execute(f"SELECT {pk} FROM {table}").fetchdf()
        assert df[pk].notna().all(), f"NULL primary key found in {table}.{pk}"
        assert df[pk].duplicated().sum() == 0, f"Duplicate primary key found in {table}.{pk}"


def test_silver_date_sanity(con):
    loans = con.execute("SELECT loan_date, due_date, return_date FROM silver_loans").fetchdf()
    members = con.execute("SELECT join_date FROM silver_members").fetchdf()
    today = pd.Timestamp.today().normalize()

    assert (pd.to_datetime(loans["due_date"]) >= pd.to_datetime(loans["loan_date"])).all(), (
        "Found due_date before loan_date"
    )


def test_silver_money_non_negative(con):
    loans = con.execute("SELECT fine_charged FROM silver_loans").fetchdf()
    items = con.execute("SELECT replacement_cost FROM silver_items").fetchdf()

    assert (loans["fine_charged"].dropna() >= 0).all(), "Found negative fine_charged"
    assert (items["replacement_cost"].dropna() >= 0).all(), "Found negative replacement_cost"


