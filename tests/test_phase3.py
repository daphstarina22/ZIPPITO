"""Pytest verification suite for Phase 2 counterfactual fix & Phase 3 (M4) experiment."""

from __future__ import annotations

from pathlib import Path
import duckdb
import pytest

from src.verify_phase3_pandas import compute_pandas, compute_sql

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "zippto.duckdb"


@pytest.fixture(scope="module")
def con():
    assert DB_PATH.exists(), f"DuckDB not found at {DB_PATH}. Run python src/build.py first."
    c = duckdb.connect(str(DB_PATH), read_only=True)
    yield c
    c.close()


def test_experiment_denominator_all_42000_users(con):
    rows, uniq = con.execute("SELECT COUNT(*), COUNT(DISTINCT customer_id) FROM exp_user_metrics").fetchone()
    assert (rows, uniq) == (42000, 42000)
    zero_ord = con.execute("SELECT COUNT(*) FROM exp_user_metrics WHERE post_total_orders = 0").fetchone()[0]
    assert zero_ord > 0, "Zero-order assigned users must remain in exp_user_metrics"


def test_exp_user_metrics_reconciles_to_fact_orders(con):
    u_n, u_d, u_t, u_cm = con.execute("""
        SELECT SUM(post_night_orders), SUM(post_day_orders), SUM(post_total_orders),
               ROUND(SUM(post_total_full_cm_headline), 2)
        FROM exp_user_metrics
    """).fetchone()
    f_n, f_d, f_t, f_cm = con.execute("""
        SELECT
            SUM(CASE WHEN is_night THEN 1 ELSE 0 END),
            SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END),
            COUNT(*),
            ROUND(SUM(cm_headline), 2)
        FROM fact_orders
        WHERE is_post_launch
    """).fetchone()
    assert (u_n, u_d, u_t) == (f_n, f_d, f_t)
    assert abs(u_cm - f_cm) < 0.05


def test_exp_user_weekly_complete_panel(con):
    rows, wks = con.execute("SELECT COUNT(*), COUNT(DISTINCT week_num) FROM exp_user_weekly").fetchone()
    assert wks == 8
    assert rows == 42000 * 8


def test_compliance_100pct(con):
    bad = con.execute("""
        SELECT COUNT(*) FROM exp_compliance
        WHERE (period = 'post_launch' AND day_night_band = 'night' AND experiment_group = 'free_delivery' AND delivery_fee <> 0)
           OR (period = 'post_launch' AND day_night_band = 'night' AND experiment_group = 'control' AND delivery_fee <> 25)
           OR (day_night_band = 'day' AND delivery_fee <> 15)
    """).fetchone()[0]
    assert bad == 0


def test_counterfactual_reconciles_to_actual_and_cities(con):
    all_actual = con.execute("SELECT actual_total_cm FROM ue_night_counterfactual_no_waiver WHERE city = 'ALL CITIES'").fetchone()[0]
    city_sum = con.execute("SELECT SUM(actual_total_cm) FROM ue_night_counterfactual_no_waiver WHERE city <> 'ALL CITIES'").fetchone()[0]
    wf_cm = con.execute("SELECT cm_headline FROM ue_waterfall_day_vs_night WHERE day_night_band = 'night'").fetchone()[0]
    assert abs(all_actual - wf_cm) < 0.02
    assert abs(all_actual - city_sum) < 0.05

    all_cf = con.execute("SELECT cf_total_cm FROM ue_night_counterfactual_no_waiver WHERE city = 'ALL CITIES'").fetchone()[0]
    city_cf_sum = con.execute("SELECT SUM(cf_total_cm) FROM ue_night_counterfactual_no_waiver WHERE city <> 'ALL CITIES'").fetchone()[0]
    assert abs(all_cf - city_cf_sum) < 0.05


def test_phase3_sql_matches_independent_pandas():
    pd_m = compute_pandas()
    sql_m = compute_sql()
    for k in pd_m:
        assert abs(float(sql_m[k]) - float(pd_m[k])) <= 0.01, f"{k}: sql={sql_m[k]} vs pandas={pd_m[k]}"
