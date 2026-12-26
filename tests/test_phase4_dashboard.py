"""Pytest verification for Phase 3 robustness + Phase 4 dashboard vs DuckDB SQL.

Tests 8 filter combinations (including pre-launch weeks, single night hour,
single experiment group, city/store drill-down, refund sensitivity, and empty
selection) to prove dashboard/metrics.py matches DuckDB SQL exactly.
"""

from __future__ import annotations

import sys
from pathlib import Path
import duckdb
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dashboard.metrics import (
    ALL_CITIES,
    ALL_EXP_GROUPS,
    ALL_HOUR_BANDS,
    compute_grouped_metrics,
    compute_kpis,
    filter_orders,
    load_dashboard_bundle,
)

DB_PATH = ROOT / "data" / "processed" / "zippto.duckdb"
DASH_DATA_DIR = ROOT / "dashboard" / "data"


@pytest.fixture(scope="module")
def bundle():
    assert (DASH_DATA_DIR / "fact_orders_compact.parquet").exists(), "Run python src/build.py first."
    return load_dashboard_bundle(DASH_DATA_DIR)


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(str(DB_PATH), read_only=True)
    yield c
    c.close()


def _sql_kpis(
    con,
    cities: list[str],
    hour_bands: list[str],
    weeks: list[int],
    exp_groups: list[str],
    margin_mode: str = "headline",
    store_ids: list[str] | None = None,
    hours: list[int] | None = None,
) -> dict:
    if not cities or not hour_bands or not weeks or not exp_groups or (store_ids is not None and not store_ids) or (hours is not None and not hours):
        return {"orders": 0, "gmv": 0.0, "total_cm": 0.0, "repeat_rate_pct": None, "on_time_pct": None}

    margin_col = {
        "headline": "cm_pre_store_headline",
        "sens_22": "cm_pre_store_sens_22",
        "sens_100": "cm_pre_store_sens_100",
    }[margin_mode]

    c_sql = ",".join(f"'{x}'" for x in cities)
    hb_sql = ",".join(f"'{x}'" for x in hour_bands)
    w_sql = ",".join(str(x) for x in weeks)
    e_sql = ",".join(f"'{x}'" for x in exp_groups)
    where = f"city IN ({c_sql}) AND hour_band IN ({hb_sql}) AND week_num IN ({w_sql}) AND experiment_group IN ({e_sql})"
    if store_ids is not None:
        s_sql = ",".join(f"'{x}'" for x in store_ids)
        where += f" AND store_id IN ({s_sql})"
    if hours is not None:
        h_sql = ",".join(str(x) for x in hours)
        where += f" AND hour_ist IN ({h_sql})"

    n_ord, gmv, var_cm, ot_pct = con.execute(f"""
        SELECT COUNT(*), COALESCE(SUM(gmv), 0.0), COALESCE(SUM({margin_col}), 0.0),
               AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END) * 100.0
        FROM fact_orders
        WHERE {where}
    """).fetchone()

    rep_pct = con.execute(f"""
        WITH cc AS (
            SELECT customer_id, COUNT(*) AS cnt FROM fact_orders WHERE {where} GROUP BY customer_id
        )
        SELECT CASE WHEN COUNT(*) > 0 THEN 100.0 * SUM(CASE WHEN cnt >= 2 THEN 1 ELSE 0 END) / COUNT(*) ELSE NULL END
        FROM cc
    """).fetchone()[0]

    # Store cost rule mirrors dashboard/metrics.py
    post_weeks = [w for w in weeks if w >= 9]
    night_selected = "00:00-04:00 (Night)" in hour_bands
    full_groups = set(exp_groups) == set(ALL_EXP_GROUPS)
    full_night_hours = hours is None or {0, 1, 2, 3}.issubset(set(hours))
    if not night_selected or not post_weeks:
        sc = 0.0
    elif full_groups and full_night_hours:
        pw_sql = ",".join(str(x) for x in post_weeks)
        s_clause = f"AND store_id IN ({','.join(chr(39)+x+chr(39) for x in store_ids)})" if store_ids is not None else ""
        sc = con.execute(f"""
            SELECT COALESCE(SUM(store_night_cost_inr), 0.0)
            FROM store_night_calendar
            WHERE city IN ({c_sql}) AND week_num IN ({pw_sql}) {s_clause}
        """).fetchone()[0]
    else:
        sc = con.execute(f"""
            SELECT COALESCE(SUM(night_store_cost_alloc), 0.0)
            FROM fact_orders
            WHERE {where} AND day_night_band = 'night'
        """).fetchone()[0]

    total_cm = float(var_cm) - float(sc)
    return {
        "orders": int(n_ord),
        "gmv": round(float(gmv), 2),
        "total_cm": round(total_cm, 2),
        "margin_per_order": round(total_cm / n_ord, 2) if n_ord > 0 else None,
        "repeat_rate_pct": round(float(rep_pct), 2) if rep_pct is not None else None,
        "on_time_pct": round(float(ot_pct), 2) if ot_pct is not None else None,
        "night_store_cost": round(float(sc), 2),
    }


@pytest.mark.parametrize(
    "name,cities,hour_bands,weeks,exp_groups,margin_mode,store_ids,hours",
    [
        ("post_launch_night_all", list(ALL_CITIES), ["00:00-04:00 (Night)"], list(range(9, 17)), list(ALL_EXP_GROUPS), "headline", None, None),
        ("post_launch_all_bands", list(ALL_CITIES), list(ALL_HOUR_BANDS), list(range(9, 17)), list(ALL_EXP_GROUPS), "headline", None, None),
        ("pre_launch_weeks_1_to_8", list(ALL_CITIES), list(ALL_HOUR_BANDS), list(range(1, 9)), list(ALL_EXP_GROUPS), "headline", None, None),
        ("single_city_hyderabad_night_sens22", ["Hyderabad"], ["00:00-04:00 (Night)"], list(range(9, 17)), list(ALL_EXP_GROUPS), "sens_22", None, None),
        ("single_exp_group_control_night", list(ALL_CITIES), ["00:00-04:00 (Night)"], list(range(9, 17)), ["control"], "headline", None, None),
        ("single_night_hour_01_bengaluru", ["Bengaluru"], ["00:00-04:00 (Night)"], [9, 10, 11], list(ALL_EXP_GROUPS), "sens_100", None, [1]),
        ("drill_store_SBEN00_all_post", ["Bengaluru"], list(ALL_HOUR_BANDS), list(range(9, 17)), list(ALL_EXP_GROUPS), "headline", ["SBEN00"], None),
        ("empty_city_selection", [], ["00:00-04:00 (Night)"], list(range(9, 17)), list(ALL_EXP_GROUPS), "headline", None, None),
    ],
)
def test_dashboard_kpis_match_sql(bundle, con, name, cities, hour_bands, weeks, exp_groups, margin_mode, store_ids, hours):
    dk = compute_kpis(
        bundle["orders"], bundle["store_night_calendar"],
        cities, hour_bands, weeks, exp_groups,
        margin_mode=margin_mode, store_ids=store_ids, hours=hours,
    )
    sk = _sql_kpis(con, cities, hour_bands, weeks, exp_groups, margin_mode=margin_mode, store_ids=store_ids, hours=hours)

    assert dk["orders"] == sk["orders"], f"{name}: orders {dk['orders']} != {sk['orders']}"
    assert abs(dk["gmv"] - sk["gmv"]) <= 0.05, f"{name}: gmv {dk['gmv']} != {sk['gmv']}"
    assert abs(dk["total_cm"] - sk["total_cm"]) <= 0.15, f"{name}: total_cm {dk['total_cm']} != {sk['total_cm']}"
    if sk["orders"] > 0:
        assert abs(dk["margin_per_order"] - sk["margin_per_order"]) <= 0.02, f"{name}: mpo mismatch"
        assert abs(dk["repeat_rate_pct"] - sk["repeat_rate_pct"]) <= 0.01, f"{name}: repeat mismatch"
        assert abs(dk["on_time_pct"] - sk["on_time_pct"]) <= 0.01, f"{name}: on_time mismatch"
        assert abs(dk["night_store_cost"] - sk["night_store_cost"]) <= 0.05, f"{name}: store_cost mismatch"


def test_store_cost_mode_labels(bundle):
    k_fixed = compute_kpis(bundle["orders"], bundle["store_night_calendar"], list(ALL_CITIES), ["00:00-04:00 (Night)"], list(range(9, 17)), list(ALL_EXP_GROUPS))
    assert k_fixed["store_cost_mode"] == "calendar_fixed"
    k_grp = compute_kpis(bundle["orders"], bundle["store_night_calendar"], list(ALL_CITIES), ["00:00-04:00 (Night)"], list(range(9, 17)), ["free_delivery"])
    assert k_grp["store_cost_mode"] == "pro_rata_allocated"
    k_hr = compute_kpis(bundle["orders"], bundle["store_night_calendar"], list(ALL_CITIES), ["00:00-04:00 (Night)"], list(range(9, 17)), list(ALL_EXP_GROUPS), hours=[0, 1])
    assert k_hr["store_cost_mode"] == "pro_rata_allocated"
    k_pre = compute_kpis(bundle["orders"], bundle["store_night_calendar"], list(ALL_CITIES), list(ALL_HOUR_BANDS), list(range(1, 9)), list(ALL_EXP_GROUPS))
    assert k_pre["store_cost_mode"] == "none"


def test_drilldown_partial_hours_uses_pro_rata(bundle):
    f = filter_orders(bundle["orders"], ["Bengaluru"], ["00:00-04:00 (Night)"], [9, 10], list(ALL_EXP_GROUPS), hours=[0])
    g = compute_grouped_metrics(f, bundle["store_night_calendar"], "city", ["Bengaluru"], ["00:00-04:00 (Night)"], [9, 10], list(ALL_EXP_GROUPS), hours=[0])
    expected_sc = round(float(f["night_store_cost_alloc"].sum()), 2)
    assert abs(float(g.iloc[0]["night_store_cost"]) - expected_sc) <= 0.05


def test_parquet_bundle_is_compact():
    total_mb = sum(p.stat().st_size for p in DASH_DATA_DIR.glob("*.parquet")) / (1024 * 1024)
    assert total_mb < 15.0, f"Dashboard Parquet bundle too large: {total_mb:.2f} MB"
    # Confirm no raw CSVs in dashboard/data
    assert list(DASH_DATA_DIR.glob("*.csv")) == []


def test_phase3_robustness_table_exists(con):
    cnt = con.execute("SELECT COUNT(*) FROM exp_robustness_checks").fetchone()[0]
    assert cnt == 8


def test_m2_hour_band_city_matches_sql(bundle, con):
    from dashboard.metrics import compute_hour_band_city_ue

    py_df = compute_hour_band_city_ue(bundle["orders"], bundle["store_night_calendar"], margin_mode="headline")
    sql_df = con.execute("""
        SELECT hour_band, city, orders, aov, delivery_fee_per_order, net_revenue_per_order,
               rider_cost_per_order, packaging_cost_per_order, store_cost_per_order,
               cm_headline_per_order, cm_headline
        FROM ue_by_hour_band_city
        ORDER BY hour_band_order, city
    """).df()
    assert len(py_df) == len(sql_df)
    for i in range(len(sql_df)):
        assert py_df.iloc[i]["hour_band"] == sql_df.iloc[i]["hour_band"]
        assert py_df.iloc[i]["city"] == sql_df.iloc[i]["city"]
        assert int(py_df.iloc[i]["orders"]) == int(sql_df.iloc[i]["orders"])
        assert abs(float(py_df.iloc[i]["net_revenue_per_order"]) - float(sql_df.iloc[i]["net_revenue_per_order"])) <= 0.01
        assert abs(float(py_df.iloc[i]["cm_per_order"]) - float(sql_df.iloc[i]["cm_headline_per_order"])) <= 0.01
        assert abs(float(py_df.iloc[i]["total_cm"]) - float(sql_df.iloc[i]["cm_headline"])) <= 0.05
    # All 4 night cities are currently negative
    assert (py_df.loc[py_df["hour_band"] == "00:00-04:00 (Night)", "margin_positive"] == "No").all()


def test_m6_m7_markdown_files_exist_and_m4_parquets_exported():
    assert (ROOT / "reports" / "cfo_memo.md").exists()
    assert (ROOT / "reports" / "ai_log.md").exists()
    assert (DASH_DATA_DIR / "exp_balance_tests.parquet").exists()
    assert (DASH_DATA_DIR / "exp_compliance.parquet").exists()

