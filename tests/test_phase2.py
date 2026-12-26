"""Pytest verification suite for Phase 2 (M2 unit economics & M3 12 questions)."""

from __future__ import annotations

from pathlib import Path
import duckdb
import pytest

from src.verify_phase2_pandas import compute_pandas, compute_sql

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "zippto.duckdb"


@pytest.fixture(scope="module")
def con():
    assert DB_PATH.exists(), f"DuckDB not found at {DB_PATH}. Run python src/build.py first."
    c = duckdb.connect(str(DB_PATH), read_only=True)
    yield c
    c.close()


def test_fact_orders_grain_matches_clean_delivered(con):
    a = con.execute("SELECT COUNT(*), COUNT(DISTINCT order_id) FROM fact_orders").fetchone()
    b = con.execute("SELECT COUNT(*) FROM clean_delivered_orders").fetchone()[0]
    assert a == (b, b)


def test_night_store_cost_reconciles_everywhere(con):
    expected = 16 * 56 * 2300.0
    cal_sum = con.execute("SELECT SUM(store_night_cost_inr) FROM store_night_calendar").fetchone()[0]
    fact_sum = con.execute("SELECT SUM(night_store_cost_alloc) FROM fact_orders").fetchone()[0]
    wf_sum = con.execute("SELECT SUM(night_store_cost) FROM ue_waterfall_day_vs_night").fetchone()[0]
    hb_sum = con.execute("SELECT SUM(total_store_cost) FROM ue_by_hour_band_city").fetchone()[0]
    exp_sum = con.execute("SELECT SUM(total_store_cost_alloc) FROM ue_night_by_experiment_group").fetchone()[0]
    for label, val in [("calendar", cal_sum), ("fact", fact_sum), ("waterfall", wf_sum), ("hour_band_city", hb_sum), ("exp_group", exp_sum)]:
        assert abs(val - expected) < 0.01, f"{label} store cost {val} != {expected}"


def test_day_vs_night_totals_reconcile_to_post_launch(con):
    wf_ord, wf_gmv, wf_cm = con.execute(
        "SELECT SUM(orders), ROUND(SUM(gmv), 2), ROUND(SUM(cm_headline), 2) FROM ue_waterfall_day_vs_night"
    ).fetchone()
    f_ord, f_gmv, f_cm = con.execute(
        "SELECT COUNT(*), ROUND(SUM(gmv), 2), ROUND(SUM(cm_headline), 2) FROM fact_orders WHERE is_post_launch"
    ).fetchone()
    assert wf_ord == f_ord
    assert abs(wf_gmv - f_gmv) < 0.01
    assert abs(wf_cm - f_cm) < 0.02


def test_hour_band_city_reconciles_to_waterfall(con):
    hb_ord, hb_cm = con.execute(
        "SELECT SUM(orders), ROUND(SUM(cm_headline), 2) FROM ue_by_hour_band_city"
    ).fetchone()
    wf_ord, wf_cm = con.execute(
        "SELECT SUM(orders), ROUND(SUM(cm_headline), 2) FROM ue_waterfall_day_vs_night"
    ).fetchone()
    assert hb_ord == wf_ord
    assert abs(hb_cm - wf_cm) < 0.02


def test_questions_table_complete_12(con):
    cnt, min_q, max_q, nulls = con.execute(
        "SELECT COUNT(*), MIN(q_num), MAX(q_num), SUM(CASE WHEN answer IS NULL OR sql_query IS NULL THEN 1 ELSE 0 END) FROM questions_answers"
    ).fetchone()
    assert (cnt, min_q, max_q, nulls) == (12, 1, 12, 0)


def test_q10_and_q11_binding_definitions(con):
    assert con.execute("SELECT duplicate_rows_removed FROM q10_duplicate_rows_removed").fetchone()[0] == 3702
    assert con.execute("SELECT raw_utc_rows FROM q11_utc_raw_rows").fetchone()[0] == 102224


def test_no_day_orders_carry_night_store_cost(con):
    bad = con.execute("SELECT COUNT(*) FROM fact_orders WHERE (NOT is_night OR NOT is_post_launch) AND night_store_cost_alloc <> 0").fetchone()[0]
    assert bad == 0


def test_phase2_sql_matches_independent_pandas():
    pd_m = compute_pandas()
    sql_m = compute_sql()
    for k in pd_m:
        assert abs(float(sql_m[k]) - float(pd_m[k])) <= 0.01, f"{k}: sql={sql_m[k]} vs pandas={pd_m[k]}"
