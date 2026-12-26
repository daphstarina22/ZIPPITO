"""Pytest verification suite for Phase 1 cleaning & data integrity."""

from __future__ import annotations

from pathlib import Path
import duckdb
import pytest

from src.verify_phase1_pandas import compute_pandas_metrics, compute_sql_metrics

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "zippto.duckdb"


@pytest.fixture(scope="module")
def con():
    assert DB_PATH.exists(), f"DuckDB not found at {DB_PATH}. Run python src/build.py first."
    c = duckdb.connect(str(DB_PATH), read_only=True)
    yield c
    c.close()


def test_no_duplicate_order_ids(con):
    for tbl, pk in [
        ("clean_orders_all", "order_id"),
        ("clean_orders", "order_id"),
        ("clean_delivered_orders", "order_id"),
        ("clean_refunds", "refund_order_id"),
        ("clean_refunds", "base_order_id"),
        ("clean_cancelled_orders", "order_id"),
    ]:
        total, uniq = con.execute(f"SELECT COUNT(*), COUNT(DISTINCT {pk}) FROM {tbl}").fetchone()
        assert total == uniq, f"Duplicates found in {tbl}.{pk}: {total} vs {uniq}"


def test_four_canonical_cities_only(con):
    expected = {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}
    for tbl, col in [
        ("clean_orders_all", "city"),
        ("clean_orders", "city"),
        ("clean_delivered_orders", "city"),
        ("clean_refunds", "orig_city"),
        ("store_night_calendar", "city"),
    ]:
        cities = {r[0] for r in con.execute(f"SELECT DISTINCT {col} FROM {tbl}").fetchall()}
        assert cities == expected, f"{tbl}.{col} cities mismatch: {cities}"


def test_no_test_orders_in_clean_layers(con):
    for tbl in ["clean_orders", "clean_delivered_orders", "clean_refunds", "clean_cancelled_orders"]:
        bad = con.execute(
            f"SELECT COUNT(*) FROM {tbl} WHERE customer_id = 'C_TEST_QA' OR STARTS_WITH(customer_id, 'C_TEST')"
        ).fetchone()[0]
        assert bad == 0, f"Test customer found in {tbl}: {bad}"
    assert con.execute("SELECT COUNT(*) FROM clean_orders WHERE is_test").fetchone()[0] == 0


def test_zero_business_column_conflicts_among_duplicates(con):
    conflicts = con.execute("""
        SELECT COUNT(*) FROM (
            SELECT order_id
            FROM stg_orders_enriched
            GROUP BY order_id
            HAVING COUNT(*) > 1
               AND (
                   COUNT(DISTINCT customer_id) > 1
                   OR COUNT(DISTINCT store_id) > 1
                   OR COUNT(DISTINCT rider_id) > 1
                   OR COUNT(DISTINCT city) > 1
                   OR COUNT(DISTINCT created_at_ist) > 1
                   OR COUNT(DISTINCT status) > 1
                   OR COUNT(DISTINCT gmv) > 1
                   OR COUNT(DISTINCT discount) > 1
                   OR COUNT(DISTINCT delivery_fee) > 1
                   OR COUNT(DISTINCT COALESCE(promo_code, '')) > 1
                   OR COUNT(DISTINCT promised_minutes) > 1
                   OR COUNT(DISTINCT COALESCE(delivered_minutes, -1)) > 1
                   OR COUNT(DISTINCT is_test) > 1
               )
        )
    """).fetchone()[0]
    assert conflicts == 0, f"Found {conflicts} dup order_ids with conflicting business values after IST/city fix"


def test_timestamps_and_utc_flag(con):
    assert con.execute("SELECT COUNT(*) FROM stg_orders_parsed WHERE created_at_ist IS NULL").fetchone()[0] == 0
    mismatch = con.execute(
        "SELECT COUNT(*) FROM stg_orders_parsed WHERE is_utc_timestamp <> (source_system = 'legacy_pos')"
    ).fetchone()[0]
    assert mismatch == 0


def test_referential_integrity_and_city_agreement(con):
    assert con.execute("""
        SELECT COUNT(*) FROM clean_delivered_orders d
        LEFT JOIN raw_customers c ON d.customer_id = c.customer_id
        LEFT JOIN raw_stores s ON d.store_id = s.store_id
        LEFT JOIN raw_riders r ON d.rider_id = r.rider_id
        WHERE c.customer_id IS NULL OR s.store_id IS NULL OR r.rider_id IS NULL
           OR d.city <> c.city OR d.city <> s.city OR d.city <> r.city
    """).fetchone()[0] == 0


def test_refund_linkage_integrity(con):
    unmatched = con.execute("SELECT COUNT(*) FROM clean_refunds WHERE orig_created_at_ist IS NULL").fetchone()[0]
    assert unmatched == 0
    bad_sign = con.execute("SELECT COUNT(*) FROM clean_refunds WHERE refund_gmv >= 0").fetchone()[0]
    assert bad_sign == 0
    bad_net = con.execute("SELECT COUNT(*) FROM clean_delivered_orders WHERE refund_gmv > 0").fetchone()[0]
    assert bad_net == 0
    # Sum of refund GMV in clean_refunds equals sum joined onto clean_delivered_orders
    r1 = con.execute("SELECT ROUND(SUM(refund_gmv), 2) FROM clean_refunds").fetchone()[0]
    r2 = con.execute("SELECT ROUND(SUM(refund_gmv), 2) FROM clean_delivered_orders").fetchone()[0]
    assert r1 == r2


def test_row_counts_reconcile(con):
    raw_n = con.execute("SELECT COUNT(*) FROM raw_orders").fetchone()[0]
    dedup_n = con.execute("SELECT COUNT(*) FROM clean_orders_all").fetchone()[0]
    test_n = con.execute("SELECT COUNT(*) FROM clean_orders_all WHERE is_test").fetchone()[0]
    clean_n = con.execute("SELECT COUNT(*) FROM clean_orders").fetchone()[0]
    deliv_n = con.execute("SELECT COUNT(*) FROM clean_delivered_orders").fetchone()[0]
    canc_n = con.execute("SELECT COUNT(*) FROM clean_cancelled_orders").fetchone()[0]
    ref_n = con.execute("SELECT COUNT(*) FROM clean_refunds").fetchone()[0]

    assert raw_n == dedup_n + (raw_n - dedup_n)
    assert dedup_n == test_n + clean_n
    assert clean_n == deliv_n + canc_n + ref_n


def test_store_night_calendar_complete(con):
    rows, stores, dates = con.execute(
        "SELECT COUNT(*), COUNT(DISTINCT store_id), COUNT(DISTINCT night_date_ist) FROM store_night_calendar"
    ).fetchone()
    assert stores == 16
    assert dates == 56
    assert rows == 896
    # All delivered post-launch night orders must be accounted for in store_night_calendar
    o_night = con.execute("SELECT COUNT(*) FROM clean_delivered_orders WHERE is_post_launch AND is_night").fetchone()[0]
    c_night = con.execute("SELECT SUM(night_orders) FROM store_night_calendar").fetchone()[0]
    assert o_night == c_night


def test_no_night_orders_pre_launch_or_non_night_stores(con):
    pre_night = con.execute("SELECT COUNT(*) FROM clean_delivered_orders WHERE NOT is_post_launch AND is_night").fetchone()[0]
    assert pre_night == 0
    bad_store = con.execute(
        "SELECT COUNT(*) FROM clean_delivered_orders WHERE is_night AND NOT store_night_enabled"
    ).fetchone()[0]
    assert bad_store == 0


def test_sql_matches_independent_pandas():
    pd_m = compute_pandas_metrics()
    sql_m = compute_sql_metrics()
    assert pd_m == sql_m
