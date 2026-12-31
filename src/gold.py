import pandas as pd
import duckdb
import sys
from pathlib import Path

# Ensure the project root is on Python's path no matter how the script is run
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config


def save_df(con, df: pd.DataFrame, table_name: str):
    """Helper to write a pandas DataFrame to DuckDB cleanly."""
    con.register("_tmp_df", df)
    con.execute(f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM _tmp_df")
    con.unregister("_tmp_df")


def build_gold_loans(con):
    # 1. Load Silver tables
    loans = con.execute("SELECT * FROM silver_loans").fetchdf()
    branches = con.execute("SELECT * FROM silver_branches").fetchdf()
    items = con.execute("SELECT * FROM silver_items").fetchdf()
    members = con.execute("SELECT * FROM silver_members").fetchdf()

    # 2. Ensure date columns are datetime
    for col in ["loan_date", "due_date", "return_date"]:
        loans[col] = pd.to_datetime(loans[col])

    # 3. LEFT JOIN dimensions (preserves all 30 orphan item & 60 orphan member loans)
    enriched = (
        loans
        .merge(
            branches[["branch_id", "branch_name"]],
            on="branch_id",
            how="left",
        )
        .merge(
            items[["item_id", "category", "item_type", "replacement_cost"]],
            on="item_id",
            how="left",
        )
        .merge(
            members[["member_id", "age_band"]],
            on="member_id",
            how="left",
        )
    )

    # 4. Fill missing labels from orphan IDs
    enriched["branch_name"] = enriched["branch_name"].fillna("Unknown")
    enriched["category"] = enriched["category"].fillna("Unknown")
    enriched["item_type"] = enriched["item_type"].fillna("Unknown")
    enriched["age_band"] = enriched["age_band"].fillna("Unknown")

    # 5. Add reusable time & overdue metrics
    enriched["loan_month"] = enriched["loan_date"].dt.to_period("M").dt.to_timestamp()
    enriched["is_unreturned"] = enriched["return_date"].isna()
    enriched["is_overdue"] = (
        enriched["return_date"].notna()
        & (~enriched["invalid_return_date"])
        & (enriched["return_date"] > enriched["due_date"])
    )
    enriched["days_late"] = (
        (enriched["return_date"] - enriched["due_date"]).dt.days
        .where(enriched["is_overdue"], 0)
        .astype(int)
    )

    # 6. Save to DuckDB
    save_df(con, enriched, "gold_loans")

    # Quick verification printout
    print(f"silver_loans rows:        {len(loans)}")
    print(f"gold_loans rows: {len(enriched)}")
    print(f"Unknown items (orphans):  {(enriched['category'] == 'Unknown').sum()}")
    print(f"Unknown members (orphans):{(enriched['age_band'] == 'Unknown').sum()}")
    print(f"Overdue loans:            {enriched['is_overdue'].sum()}")
    print(f"Unreturned loans:         {enriched['is_unreturned'].sum()}")


import pandas as pd


def build_gold_branch_demand_monthly(con):
    """Q1: Branch Demand & Seasonality"""
    loans = con.execute("SELECT * FROM gold_loans").fetchdf()

    branch_demand = (
        loans
        .groupby(["branch_id", "branch_name", "loan_month"], as_index=False)
        .agg(total_loans=("loan_id", "count"))
        .sort_values(["loan_month", "branch_id"])
    )

    save_df(con, branch_demand, "gold_branch_demand_monthly")
    print(f"gold_branch_demand_monthly: {len(branch_demand)} rows | total_loans={branch_demand['total_loans'].sum()}")


def build_gold_collection_utilisation(con):
    """Q2a: Most borrowed categories and item types"""
    loans = con.execute("SELECT * FROM gold_loans").fetchdf()

    collection_util = (
        loans
        .groupby(["category", "item_type"], as_index=False)
        .agg(
            total_loans=("loan_id", "count"),
            unique_items_borrowed=("item_id", "nunique"),
        )
        .sort_values("total_loans", ascending=False)
    )

    save_df(con, collection_util, "gold_collection_utilisation")
    print(f"gold_collection_utilisation: {len(collection_util)} rows | total_loans={collection_util['total_loans'].sum()}")


def build_gold_branch_stock_turnover(con):
    """Q2b: Stock turnover per branch (loans per item held)"""
    loans = con.execute("SELECT * FROM gold_loans").fetchdf()
    items = con.execute("SELECT item_id, home_branch_id FROM silver_items").fetchdf()

    branch_stock = (
        items
        .groupby("home_branch_id", as_index=False)
        .agg(total_items_held=("item_id", "count"))
        .rename(columns={"home_branch_id": "branch_id"})
    )
    branch_loans = (
        loans
        .groupby(["branch_id", "branch_name"], as_index=False)
        .agg(total_loans=("loan_id", "count"))
    )

    stock_turnover = branch_loans.merge(branch_stock, on="branch_id", how="left")
    stock_turnover["total_items_held"] = stock_turnover["total_items_held"].fillna(0).astype(int)
    stock_turnover["stock_turnover"] = (
        stock_turnover["total_loans"] / stock_turnover["total_items_held"].replace(0, pd.NA)
    ).round(2)
    stock_turnover = stock_turnover.sort_values("stock_turnover", ascending=False)

    save_df(con, stock_turnover, "gold_branch_stock_turnover")
    print(f"gold_branch_stock_turnover: {len(stock_turnover)} rows | total_loans={stock_turnover['total_loans'].sum()}")


def build_gold_member_engagement(con):
    """Q3: Loan volumes and active member share by age_band"""
    loans = con.execute("SELECT * FROM gold_loans").fetchdf()
    members = con.execute("SELECT member_id, age_band FROM silver_members").fetchdf()

    registered = (
        members.assign(age_band=members["age_band"].fillna("Unknown"))
        .groupby("age_band", as_index=False)
        .agg(registered_members=("member_id", "nunique"))
    )
    borrowing = (
        loans
        .groupby("age_band", as_index=False)
        .agg(
            active_members=("member_id", "nunique"),
            total_loans=("loan_id", "count"),
        )
    )

    member_engagement = registered.merge(borrowing, on="age_band", how="outer")
    member_engagement[["registered_members", "active_members", "total_loans"]] = (
        member_engagement[["registered_members", "active_members", "total_loans"]]
        .fillna(0)
        .astype(int)
    )
    member_engagement["pct_active_members"] = (
        member_engagement["active_members"] * 100.0
        / member_engagement["registered_members"].replace(0, float("nan"))
    ).round(1)
    member_engagement = member_engagement.sort_values("age_band")

    save_df(con, member_engagement, "gold_member_engagement")
    print(f"gold_member_engagement: {len(member_engagement)} rows | total_loans={member_engagement['total_loans'].sum()}")


def build_gold_overdue_and_risk(con):
    """Q4: Overdue rate, avg days late, and unreturned replacement cost at risk"""
    loans = con.execute("SELECT * FROM gold_loans").fetchdf()

    loans["unreturned_cost"] = loans["replacement_cost"].fillna(0).where(loans["is_unreturned"], 0)
    loans["overdue_days_only"] = loans["days_late"].where(loans["is_overdue"], pd.NA)

    overdue_risk = (
        loans
        .groupby(["branch_name", "category", "age_band"], as_index=False)
        .agg(
            total_loans=("loan_id", "count"),
            overdue_loans=("is_overdue", "sum"),
            avg_days_late=("overdue_days_only", "mean"),
            unreturned_items=("is_unreturned", "sum"),
            unreturned_replacement_cost_at_risk=("unreturned_cost", "sum"),
        )
    )
    overdue_risk["overdue_rate_pct"] = (
        overdue_risk["overdue_loans"] * 100.0
        / overdue_risk["total_loans"].replace(0, pd.NA)
    ).round(2)
    overdue_risk["avg_days_late"] = pd.to_numeric(overdue_risk["avg_days_late"], errors="coerce").round(1)
    overdue_risk["unreturned_replacement_cost_at_risk"] = (
        overdue_risk["unreturned_replacement_cost_at_risk"].round(2)
    )

    save_df(con, overdue_risk, "gold_overdue_and_risk")
    print(f"gold_overdue_and_risk: {len(overdue_risk)} rows | total_loans={overdue_risk['total_loans'].sum()}")



def main():
    con = duckdb.connect(str(config.DB_PATH))
    try:
        build_gold_loans(con)
        build_gold_branch_demand_monthly(con)
        build_gold_collection_utilisation(con)
        build_gold_branch_stock_turnover(con)
        build_gold_member_engagement(con)
        build_gold_overdue_and_risk(con)
    finally:
        con.close()

if __name__ == "__main__":
    main()