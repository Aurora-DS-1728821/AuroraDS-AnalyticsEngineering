# ============================================================
# 1. IMPORTS & CONFIG
# ============================================================
import pandas as pd
import pytest

from src.silver import (
    CATEGORY_MAP,
    clean_money_column,
    fix_negative_fines,
    map_values,
    standardise_date_format,
)

# ============================================================
# 2. DEFINE UNIT TESTS
# ============================================================


def test_standardise_date_format_mixed():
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


def test_clean_money_column_currency_and_nulls():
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
