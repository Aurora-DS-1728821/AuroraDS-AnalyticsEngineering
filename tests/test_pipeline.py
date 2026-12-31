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



from src.gold import (
    build_gold_loans,
    build_gold_branch_demand_monthly,
    build_gold_collection_utilisation,
    build_gold_branch_stock_turnover,
    build_gold_member_engagement,
    build_gold_overdue_and_risk,
    save_df,
)



# ---------------------------------------------------------
# 4. GOLD TABLES DATA QUALITY TESTS
# ---------------------------------------------------------
def test_gold_loans_no_join_fan_out(con):
    silver_count = con.execute("SELECT COUNT(*) FROM silver_loans").fetchone()[0]
    gold_count = con.execute("SELECT COUNT(*) FROM gold_loans").fetchone()[0]

    assert gold_count == silver_count, (
        f"Join fan-out or dropped rows! silver_loans={silver_count}, gold_loans={gold_count}"
    )


def test_gold_orphan_retention(con):
    unknown_items = con.execute(
        "SELECT COUNT(*) FROM gold_loans WHERE category = 'Unknown'"
    ).fetchone()[0]
    unknown_members = con.execute(
        "SELECT COUNT(*) FROM gold_loans WHERE age_band = 'Unknown'"
    ).fetchone()[0]

    assert unknown_items == 30, f"Expected 30 orphan item loans, got {unknown_items}"
    assert unknown_members == 60, f"Expected 60 orphan member loans, got {unknown_members}"


def test_gold_summary_loan_totals_reconcile(con):
    silver_total = con.execute("SELECT COUNT(*) FROM silver_loans").fetchone()[0]

    for table in [
        "gold_branch_demand_monthly",
        "gold_collection_utilisation",
        "gold_branch_stock_turnover",
        "gold_member_engagement",
        "gold_overdue_and_risk",
    ]:
        gold_sum = con.execute(f"SELECT SUM(total_loans) FROM {table}").fetchone()[0]
        assert gold_sum == silver_total, (
            f"Loan total mismatch in {table}: expected {silver_total}, got {gold_sum}"
        )


def test_gold_fine_revenue_reconciles(con):
    silver_fines = con.execute("SELECT SUM(fine_charged) FROM silver_loans").fetchone()[0] or 0.0
    gold_fines = con.execute("SELECT SUM(fine_charged) FROM gold_loans").fetchone()[0] or 0.0

    assert round(gold_fines, 2) == round(silver_fines, 2), (
        f"Fine sum mismatch! silver={silver_fines:.2f}, gold={gold_fines:.2f}"
    )


# =========================================================
# 5. INTEGRATION TESTS (IN-MEMORY MOCK DATA)
# =========================================================
def test_gold_pipeline_integration_in_memory():
    """
    Runs the full Gold layer against a tiny controlled dataset in memory
    and verifies orphan handling, overdue logic, turnover, and risk cost.
    """
    mem_con = duckdb.connect(":memory:")
    try:
        # Mock Silver dimensions
        branches = pd.DataFrame({
            "branch_id": ["B1", "B2"],
            "branch_name": ["Central", "West"],
        })
        items = pd.DataFrame({
            "item_id": ["I1", "I2", "I3"],
            "home_branch_id": ["B1", "B1", "B2"],
            "category": ["Fiction", "Sci-Fi", "History"],
            "item_type": ["Book", "Book", "DVD"],
            "replacement_cost": [10.0, 20.0, 15.0],
        })
        members = pd.DataFrame({
            "member_id": ["M1", "M2"],
            "age_band": ["18-34", "35-59"],
        })
        # Mock Silver loans:
        # L1: On-time loan
        # L2: Overdue by 5 days (M1, I2, B1)
        # L3: Unreturned loan with orphan item & orphan member (replacement_cost NaN)
        # L4: Invalid return date (must NOT be counted as overdue)
        loans = pd.DataFrame({
            "loan_id": ["L1", "L2", "L3", "L4"],
            "branch_id": ["B1", "B1", "B2", "B2"],
            "item_id": ["I1", "I2", "I_ORPHAN", "I3"],
            "member_id": ["M1", "M1", "M_ORPHAN", "M2"],
            "loan_date": pd.to_datetime(["2025-01-05", "2025-01-10", "2025-02-01", "2025-02-05"]),
            "due_date": pd.to_datetime(["2025-01-19", "2025-01-24", "2025-02-15", "2025-02-19"]),
            "return_date": pd.to_datetime(["2025-01-18", "2025-01-29", pd.NaT, "2025-02-01"]),
            "fine_charged": [0.0, 2.5, 0.0, 0.0],
            "fine_imputed": [False, False, False, False],
            "invalid_return_date": [False, False, False, True],
        })

        save_df(mem_con, branches, "silver_branches")
        save_df(mem_con, items, "silver_items")
        save_df(mem_con, members, "silver_members")
        save_df(mem_con, loans, "silver_loans")

        # Run full Gold layer
        build_gold_loans(mem_con)
        build_gold_branch_demand_monthly(mem_con)
        build_gold_collection_utilisation(mem_con)
        build_gold_branch_stock_turnover(mem_con)
        build_gold_member_engagement(mem_con)
        build_gold_overdue_and_risk(mem_con)

        # Assert enriched table preserved all 4 loans and handled orphans/overdue
        gold_loans = mem_con.execute("SELECT * FROM gold_loans ORDER BY loan_id").fetchdf()
        assert len(gold_loans) == 4
        assert gold_loans.loc[gold_loans["loan_id"] == "L2", "is_overdue"].iloc[0] == True
        assert gold_loans.loc[gold_loans["loan_id"] == "L2", "days_late"].iloc[0] == 5
        assert gold_loans.loc[gold_loans["loan_id"] == "L3", "category"].iloc[0] == "Unknown"
        assert gold_loans.loc[gold_loans["loan_id"] == "L3", "age_band"].iloc[0] == "Unknown"
        assert gold_loans.loc[gold_loans["loan_id"] == "L3", "is_unreturned"].iloc[0] == True
        assert gold_loans.loc[gold_loans["loan_id"] == "L4", "is_overdue"].iloc[0] == False

        # Assert stock turnover (B1: 2 loans / 2 items = 1.0, B2: 2 loans / 1 item = 2.0)
        turnover = mem_con.execute("SELECT branch_id, stock_turnover FROM gold_branch_stock_turnover").fetchdf()
        assert turnover.loc[turnover["branch_id"] == "B1", "stock_turnover"].iloc[0] == 1.0
        assert turnover.loc[turnover["branch_id"] == "B2", "stock_turnover"].iloc[0] == 2.0

        # Assert member engagement (3 age bands: 18-34, 35-59, Unknown)
        engagement = mem_con.execute("SELECT * FROM gold_member_engagement").fetchdf()
        assert len(engagement) == 3
        assert engagement["total_loans"].sum() == 4
        assert pd.isna(
            engagement.loc[engagement["age_band"] == "Unknown", "pct_active_members"].iloc[0]
        )
    finally:
        mem_con.close()



