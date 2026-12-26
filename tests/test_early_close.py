"""Tests for Bonus 3: Should night delivery close earlier? (01:00, 02:00, 03:00 IST)."""

from __future__ import annotations

import sys
from pathlib import Path
import duckdb
import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dashboard.metrics import load_dashboard_bundle
from src.early_close_analysis import compute_early_close

DB_PATH = ROOT / "data" / "processed" / "zippto.duckdb"
PARQUET_PATH = ROOT / "dashboard" / "data" / "bonus_early_close.parquet"
REPORT_PATH = ROOT / "reports" / "early_close_report.md"


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(str(DB_PATH), read_only=True)
    yield c
    c.close()


def test_early_close_parquet_matches_live_duckdb(con):
    assert PARQUET_PATH.exists(), "Run python src/early_close_analysis.py first."
    bundle = load_dashboard_bundle()
    assert "bonus_early_close" in bundle
    pq = bundle["bonus_early_close"]
    live = compute_early_close(con)
    assert len(pq) == 30  # 2 scenarios * 3 close times * (ALL CITIES + 4 cities)
    assert list(pq.columns) == list(live.columns)
    assert pq.equals(live)


def test_early_close_reconciles_with_existing_counterfactual(con):
    cf = con.execute("""
        SELECT city, actual_orders, actual_total_cm, cf_orders_no_waiver, cf_total_cm
        FROM ue_night_counterfactual_no_waiver
    """).df().set_index("city")

    # Independent SQL sum of dropped hours (1..3) + kept hour (0) must match counterfactual identically
    hr0 = con.execute("""
        WITH cs AS (
            SELECT c.city,
                   COUNT(*) * 1.0 / SUM(CASE WHEN e.experiment_group = 'control' THEN 1 ELSE 0 END) AS scale_f
            FROM raw_experiment_assignment e
            JOIN raw_customers c ON e.customer_id = c.customer_id
            GROUP BY c.city
        )
        SELECT f.city,
               COUNT(*) AS cur_o0,
               SUM(f.cm_pre_store_headline) AS cur_v0,
               SUM(CASE WHEN f.experiment_group='control' THEN 1 ELSE 0 END) * cs.scale_f AS nw_o0,
               SUM(CASE WHEN f.experiment_group='control' THEN f.cm_pre_store_headline ELSE 0.0 END) * cs.scale_f AS nw_v0
        FROM fact_orders f
        JOIN cs ON f.city = cs.city
        WHERE f.is_post_launch AND f.is_night AND f.hour_ist = 0
        GROUP BY f.city, cs.scale_f
    """).df().set_index("city")

    ec = load_dashboard_bundle()["bonus_early_close"]
    c01 = ec[(ec["scenario"] == "Current Fees (blended)") & (ec["close_at"] == "01:00")].set_index("city")
    n01 = ec[(ec["scenario"] == "No-Waiver ₹25 Model") & (ec["close_at"] == "01:00")].set_index("city")

    for city in ["Bengaluru", "Mumbai", "Hyderabad", "Gurugram"]:
        sn = 224
        assert abs((hr0.loc[city, "cur_o0"] + c01.loc[city, "orders_lost"]) - cf.loc[city, "actual_orders"]) < 0.01
        assert abs((hr0.loc[city, "cur_v0"] + c01.loc[city, "margin_lost_before_store_cost"] - sn * 2300) - cf.loc[city, "actual_total_cm"]) < 0.05
        assert abs((hr0.loc[city, "nw_o0"] + n01.loc[city, "orders_lost"]) - cf.loc[city, "cf_orders_no_waiver"]) <= 0.1
        assert abs((hr0.loc[city, "nw_v0"] + n01.loc[city, "margin_lost_before_store_cost"] - sn * 2300) - cf.loc[city, "cf_total_cm"]) < 0.05

    # Overall equals sum of 4 cities
    for scen in ["Current Fees (blended)", "No-Waiver ₹25 Model"]:
        for ca in ["01:00", "02:00", "03:00"]:
            sub = ec[(ec["scenario"] == scen) & (ec["close_at"] == ca)]
            tot_row = sub[sub["city"] == "ALL CITIES"].iloc[0]
            cities_sub = sub[sub["city"] != "ALL CITIES"]
            assert abs(tot_row["orders_lost"] - cities_sub["orders_lost"].sum()) <= 0.2
            assert abs(tot_row["margin_lost_before_store_cost"] - cities_sub["margin_lost_before_store_cost"].sum()) <= 0.05
            assert abs(tot_row["store_cost_saving_per_sn_be"] - (tot_row["margin_lost_before_store_cost"] / 896.0)) <= 0.02


def test_early_close_monotonic_and_report_caveats():
    ec = load_dashboard_bundle()["bonus_early_close"]
    for scen in ["Current Fees (blended)", "No-Waiver ₹25 Model"]:
        for city in ["ALL CITIES", "Bengaluru", "Mumbai", "Hyderabad", "Gurugram"]:
            s = ec[(ec["scenario"] == scen) & (ec["city"] == city)].set_index("close_at")
            assert s.loc["01:00", "orders_lost"] > s.loc["02:00", "orders_lost"] > s.loc["03:00", "orders_lost"] > 0
            assert s.loc["01:00", "margin_lost_before_store_cost"] > s.loc["02:00", "margin_lost_before_store_cost"] > s.loc["03:00", "margin_lost_before_store_cost"] > 0
            assert s.loc["01:00", "store_cost_saving_per_sn_be"] > s.loc["02:00", "store_cost_saving_per_sn_be"] > s.loc["03:00", "store_cost_saving_per_sn_be"] > 0

    assert REPORT_PATH.exists()
    txt = REPORT_PATH.read_text(encoding="utf-8").lower()
    assert "not" in txt and "store-cost savings" in txt
    assert "lost" in txt and "unaffected" in txt


def test_what_if_tab_renders_early_close_both_scenarios():
    at = AppTest.from_file(str(ROOT / "dashboard" / "app.py"), default_timeout=60).run()
    assert not at.exception
    assert any("Should Night Delivery Close Earlier?" in s.value for s in at.subheader)
    assert any("₹196.31 / SN" in m.value for m in at.metric)  # default No-Waiver ₹25, close 03:00
    at.radio(key="ec_scenario").set_value("Current Fees (blended)").run()
    assert not at.exception
    assert any("₹162.84 / SN" in m.value for m in at.metric)  # Current Fees, close 03:00
