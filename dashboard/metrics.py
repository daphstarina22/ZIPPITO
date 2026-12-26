"""Pure-Python metric engine for the Zippto Night Owl Streamlit dashboard.

Kept free of Streamlit calls so tests/test_phase4_dashboard.py can test exact
numerical agreement with DuckDB SQL across arbitrary filter combinations,
including pre-launch weeks and empty selections.
"""

from __future__ import annotations

from pathlib import Path
import pandas as pd

DATA_DIR = Path(__file__).resolve().parent / "data"

MARGIN_COL_MAP = {
    "headline": "cm_pre_store_headline",
    "sens_22": "cm_pre_store_sens_22",
    "sens_100": "cm_pre_store_sens_100",
}

ALL_CITIES = ("Bengaluru", "Gurugram", "Hyderabad", "Mumbai")
ALL_HOUR_BANDS = ("00:00-04:00 (Night)", "06:00-22:00 (Daytime)", "22:00-24:00 (Late PM)")
ALL_WEEKS = tuple(range(1, 17))
ALL_EXP_GROUPS = ("control", "free_delivery")
ALL_NIGHT_HOURS = (0, 1, 2, 3)


def load_dashboard_bundle(data_dir: Path = DATA_DIR) -> dict[str, pd.DataFrame]:
    bundle = {
        "orders": pd.read_parquet(data_dir / "fact_orders_compact.parquet"),
        "store_night_calendar": pd.read_parquet(data_dir / "store_night_calendar.parquet"),
        "exp_effects": pd.read_parquet(data_dir / "exp_treatment_effects.parquet"),
        "exp_weekly": pd.read_parquet(data_dir / "exp_weekly_effects.parquet"),
        "exp_robustness": pd.read_parquet(data_dir / "exp_robustness_checks.parquet"),
        "exp_city": pd.read_parquet(data_dir / "exp_city_effects.parquet"),
        "exp_diagnostics": pd.read_parquet(data_dir / "exp_diagnostics.parquet"),
        "counterfactual": pd.read_parquet(data_dir / "counterfactual_no_waiver.parquet"),
        "dq_waterfall": pd.read_parquet(data_dir / "dq_audit_waterfall.parquet"),
        "dq_issues": pd.read_parquet(data_dir / "dq_issues_summary.parquet"),
        "questions": pd.read_parquet(data_dir / "questions_answers.parquet"),
    }
    for key, fname in [
        ("exp_balance", "exp_balance_tests.parquet"),
        ("exp_compliance", "exp_compliance.parquet"),
        ("bonus_day_behavior", "bonus_day_behavior.parquet"),
        ("bonus_night_forecast", "bonus_night_forecast.parquet"),
        ("bonus_forecast_backtest", "bonus_forecast_backtest.parquet"),
        ("bonus_early_close", "bonus_early_close.parquet"),
    ]:
        p = data_dir / fname
        if p.exists():
            bundle[key] = pd.read_parquet(p)
    return bundle


def filter_orders(
    orders: pd.DataFrame,
    cities: list[str],
    hour_bands: list[str],
    weeks: list[int],
    exp_groups: list[str],
    store_ids: list[str] | None = None,
    hours: list[int] | None = None,
) -> pd.DataFrame:
    if not cities or not hour_bands or not weeks or not exp_groups:
        return orders.iloc[0:0].copy()
    mask = (
        orders["city"].isin(cities)
        & orders["hour_band"].isin(hour_bands)
        & orders["week_num"].isin(weeks)
        & orders["experiment_group"].isin(exp_groups)
    )
    if store_ids is not None:
        if not store_ids:
            return orders.iloc[0:0].copy()
        mask &= orders["store_id"].isin(store_ids)
    if hours is not None:
        if not hours:
            return orders.iloc[0:0].copy()
        mask &= orders["hour_ist"].isin(hours)
    return orders.loc[mask].copy()


def resolve_night_store_cost(
    filtered: pd.DataFrame,
    calendar: pd.DataFrame,
    cities: list[str],
    hour_bands: list[str],
    weeks: list[int],
    exp_groups: list[str],
    store_ids: list[str] | None = None,
    hours: list[int] | None = None,
) -> tuple[float, str, str]:
    """Compute night store cost consistently with active filters.

    Rules:
    - No night band selected OR only pre-launch weeks (W1-W8) OR empty filter -> 0.0
    - Full night band (all hours 0-3) AND both experiment groups selected ->
      EXACT calendar fixed cost from store_night_calendar (includes zero-order store-nights).
    - Single experiment group OR subset of night hours ->
      PRO-RATA allocated share (INR 2,300 / total store-night orders) carried by matching
      night orders, with an explicit warning label.
    """
    night_band_selected = "00:00-04:00 (Night)" in hour_bands
    post_weeks = [w for w in weeks if w >= 9]
    if not cities or not night_band_selected or not post_weeks or not exp_groups:
        return 0.0, "none", "No night store cost applies (pre-launch weeks, day-only band, or empty selection)."

    full_groups = set(exp_groups) == set(ALL_EXP_GROUPS)
    full_night_hours = hours is None or set(ALL_NIGHT_HOURS).issubset(set(hours))

    if full_groups and full_night_hours:
        cmask = calendar["city"].isin(cities) & calendar["week_num"].isin(post_weeks)
        if store_ids is not None:
            cmask &= calendar["store_id"].isin(store_ids)
        cost = float(calendar.loc[cmask, "store_night_cost_inr"].sum())
        return (
            cost,
            "calendar_fixed",
            f"Exact fixed cost from store-night calendar (₹2,300 × {int(cmask.sum()):,} night-enabled store-nights, incl. zero-order nights).",
        )

    # Partial night hours or single experiment group -> pro-rata allocated cost
    cost = float(filtered.loc[filtered["day_night_band"] == "night", "night_store_cost_alloc"].sum())
    reason_parts = []
    if not full_groups:
        reason_parts.append(f"single experiment group ({', '.join(exp_groups)})")
    if not full_night_hours:
        selected_nh = sorted(h for h in (hours or []) if h in ALL_NIGHT_HOURS)
        reason_parts.append(f"subset of night hours ({selected_nh})")
    reason = " and ".join(reason_parts)
    return (
        cost,
        "pro_rata_allocated",
        f"Pro-rata allocated cost (₹2,300 / store-night orders) because {reason} is selected. "
        "This is an accounting allocation — NOT the causal cost saved if that group or hour were removed.",
    )


def compute_kpis(
    orders: pd.DataFrame,
    calendar: pd.DataFrame,
    cities: list[str],
    hour_bands: list[str],
    weeks: list[int],
    exp_groups: list[str],
    margin_mode: str = "headline",
    store_ids: list[str] | None = None,
    hours: list[int] | None = None,
) -> dict:
    filtered = filter_orders(orders, cities, hour_bands, weeks, exp_groups, store_ids=store_ids, hours=hours)
    store_cost, cost_mode, cost_note = resolve_night_store_cost(
        filtered, calendar, cities, hour_bands, weeks, exp_groups, store_ids=store_ids, hours=hours
    )

    n_orders = int(len(filtered))
    if n_orders == 0:
        return {
            "orders": 0,
            "gmv": 0.0,
            "net_gmv": 0.0,
            "refund_gmv": 0.0,
            "aov": None,
            "var_cm": 0.0,
            "night_store_cost": round(store_cost, 2),
            "store_cost_mode": cost_mode,
            "store_cost_note": cost_note,
            "total_cm": round(-store_cost, 2),
            "margin_per_order": None,
            "unique_customers": 0,
            "repeat_customers": 0,
            "repeat_rate_pct": None,
            "on_time_pct": None,
            "refund_rate_gmv_pct": None,
        }

    margin_col = MARGIN_COL_MAP[margin_mode]
    gmv = float(filtered["gmv"].sum())
    refund_gmv = float(filtered["refund_gmv"].sum())
    var_cm = float(filtered[margin_col].sum())
    total_cm = var_cm - store_cost

    cust_counts = filtered.groupby("customer_key", sort=False).size()
    uniq_cust = int(len(cust_counts))
    rep_cust = int((cust_counts >= 2).sum())

    return {
        "orders": n_orders,
        "gmv": round(gmv, 2),
        "net_gmv": round(gmv + refund_gmv, 2),
        "refund_gmv": round(refund_gmv, 2),
        "aov": round(gmv / n_orders, 2),
        "var_cm": round(var_cm, 2),
        "night_store_cost": round(store_cost, 2),
        "store_cost_mode": cost_mode,
        "store_cost_note": cost_note,
        "total_cm": round(total_cm, 2),
        "margin_per_order": round(total_cm / n_orders, 2),
        "unique_customers": uniq_cust,
        "repeat_customers": rep_cust,
        "repeat_rate_pct": round(100.0 * rep_cust / uniq_cust, 2) if uniq_cust > 0 else None,
        "on_time_pct": round(100.0 * float(filtered["is_on_time"].mean()), 2),
        "refund_rate_gmv_pct": round(100.0 * (-refund_gmv) / gmv, 2) if gmv > 0 else None,
    }


def compute_grouped_metrics(
    filtered: pd.DataFrame,
    calendar: pd.DataFrame,
    group_col: str,
    cities: list[str],
    hour_bands: list[str],
    weeks: list[int],
    exp_groups: list[str],
    margin_mode: str = "headline",
    hours: list[int] | None = None,
) -> pd.DataFrame:
    """Drill-down aggregator for city, store_id, or hour_ist."""
    if len(filtered) == 0:
        return pd.DataFrame(columns=[
            group_col, "orders", "gmv", "aov", "var_cm", "night_store_cost",
            "total_cm", "margin_per_order", "repeat_rate_pct", "on_time_pct", "refund_rate_gmv_pct"
        ])
    margin_col = MARGIN_COL_MAP[margin_mode]
    full_groups = set(exp_groups) == set(ALL_EXP_GROUPS)
    full_night_hours = hours is None or set(ALL_NIGHT_HOURS).issubset(set(hours))
    night_selected = "00:00-04:00 (Night)" in hour_bands
    post_weeks = [w for w in weeks if w >= 9]

    rows = []
    for key, g in filtered.groupby(group_col, sort=True):
        n = len(g)
        gmv = float(g["gmv"].sum())
        ref = float(g["refund_gmv"].sum())
        var_cm = float(g[margin_col].sum())
        # Fixed calendar store cost for city & store_id when full night scope; pro-rata for hour_ist or partial scope
        if group_col == "city" and full_groups and full_night_hours and night_selected and post_weeks:
            cmask = calendar["city"].eq(key) & calendar["week_num"].isin(post_weeks)
            sc = float(calendar.loc[cmask, "store_night_cost_inr"].sum())
        elif group_col == "store_id" and full_groups and full_night_hours and night_selected and post_weeks:
            cmask = calendar["store_id"].eq(key) & calendar["week_num"].isin(post_weeks)
            sc = float(calendar.loc[cmask, "store_night_cost_inr"].sum())
        else:
            sc = float(g.loc[g["day_night_band"] == "night", "night_store_cost_alloc"].sum())
        tot_cm = var_cm - sc
        cc = g.groupby("customer_key", sort=False).size()
        rep_pct = round(100.0 * float((cc >= 2).sum()) / len(cc), 2) if len(cc) > 0 else 0.0
        rows.append({
            group_col: key,
            "orders": int(n),
            "gmv": round(gmv, 2),
            "aov": round(gmv / n, 2),
            "var_cm": round(var_cm, 2),
            "night_store_cost": round(sc, 2),
            "total_cm": round(tot_cm, 2),
            "margin_per_order": round(tot_cm / n, 2),
            "repeat_rate_pct": rep_pct,
            "on_time_pct": round(100.0 * float(g["is_on_time"].mean()), 2),
            "refund_rate_gmv_pct": round(100.0 * (-ref) / gmv, 2) if gmv > 0 else 0.0,
        })
    return pd.DataFrame(rows)


def compute_hour_band_city_ue(
    orders: pd.DataFrame,
    calendar: pd.DataFrame,
    margin_mode: str = "headline",
) -> pd.DataFrame:
    """Post-launch (W9–W16) M2 Unit Economics table by hour band x city.

    Shows the full bridge per order:
      GMV -> discount -> 22% goods margin -> delivery fee -> net revenue
      -> rider cost -> packaging -> night store cost -> contribution margin.
    Matches SQL table `ue_by_hour_band_city` to the paisa under headline mode.
    """
    post = orders[orders["is_post_launch"]].copy()
    margin_col = MARGIN_COL_MAP[margin_mode]
    band_order = {
        "00:00-04:00 (Night)": 1,
        "04:00-06:00 (Early AM)": 2,
        "06:00-22:00 (Daytime)": 3,
        "22:00-24:00 (Late PM)": 4,
    }
    city_sc = calendar.groupby("city")["store_night_cost_inr"].sum().to_dict()

    rows = []
    for (hb, city), g in post.groupby(["hour_band", "city"], sort=True):
        n = int(len(g))
        gmv = float(g["gmv"].sum())
        disc = float(g["discount"].sum())
        gm22 = float((g["gmv"] - g["discount"]).sum() * 0.22)
        fee = float(g["delivery_fee"].sum())
        net_rev = gm22 + fee
        ref_gmv = float(g["refund_gmv"].sum())
        rider = float(g["rider_cost"].sum())
        pkg = float(g["packaging_cost"].sum())
        sc = float(city_sc.get(city, 0.0)) if hb == "00:00-04:00 (Night)" else 0.0
        var_cm = float(g[margin_col].sum())
        cm = var_cm - sc
        cm_po = cm / n
        rows.append({
            "hour_band_order": band_order.get(hb, 99),
            "hour_band": hb,
            "city": city,
            "orders": n,
            "gmv_per_order": round(gmv / n, 2),
            "discount_per_order": round(disc / n, 2),
            "goods_margin_22_per_order": round(gm22 / n, 2),
            "delivery_fee_per_order": round(fee / n, 2),
            "net_revenue_per_order": round((net_rev + (0.22 * ref_gmv if margin_mode == "sens_22" else (ref_gmv if margin_mode == "sens_100" else 0.0))) / n, 2),
            "rider_cost_per_order": round(rider / n, 2),
            "packaging_cost_per_order": round(pkg / n, 2),
            "store_cost_per_order": round(sc / n, 2),
            "cm_per_order": round(cm_po, 2),
            "total_cm": round(cm, 2),
            "margin_positive": "Yes" if cm_po > 0 else "No",
        })
    df = pd.DataFrame(rows).sort_values(["hour_band_order", "city"]).drop(columns=["hour_band_order"]).reset_index(drop=True)
    return df


def compute_store_consolidation_scenario(
    counterfactual: pd.DataFrame,
    city: str,
    n_stores: int,
    retention_pct: float,
    extra_rider_cost: float,
    nights_per_store: int = 56,
    cost_per_store_night: float = 2300.0,
    baseline_stores: int = 4,
) -> dict:
    """Compute 'What would have to be true?' night-store consolidation scenario.

    Anchored strictly to the existing 8-week no-waiver counterfactual at ₹25 fee
    (`counterfactual_no_waiver.parquet`). Uses exact recovered baseline variable
    CM (`cf_total_cm + baseline_fixed_cost`) so that at (4 stores, 100% retention,
    ₹0 extra rider cost) the output equals `cf_total_cm` to ₹0.00.
    """
    if n_stores not in (1, 2, 3, 4):
        raise ValueError(f"n_stores must be in 1..4, got {n_stores}")
    if not (0.0 <= float(retention_pct) <= 100.0):
        raise ValueError(f"retention_pct must be between 0 and 100, got {retention_pct}")
    if float(extra_rider_cost) < 0.0:
        raise ValueError(f"extra_rider_cost must be >= 0, got {extra_rider_cost}")
    row = counterfactual.loc[counterfactual["city"] == city]
    if len(row) == 0:
        raise ValueError(f"City not found in counterfactual table: {city}")
    r = row.iloc[0]

    cf_orders_4 = float(r["cf_orders_no_waiver"])
    cf_total_cm_4 = float(r["cf_total_cm"])
    baseline_fixed_cost = baseline_stores * nights_per_store * cost_per_store_night
    # Recover exact total baseline variable CM (avoids 2-decimal rounding drift in cf_var_cm_per_order)
    base_var_cm_total = cf_total_cm_4 + baseline_fixed_cost
    base_var_cm_per_order = base_var_cm_total / cf_orders_4

    retained_orders = cf_orders_4 * (retention_pct / 100.0)
    adj_var_cm_per_order = base_var_cm_per_order - extra_rider_cost
    fixed_cost = n_stores * nights_per_store * cost_per_store_night
    night_margin_total = retained_orders * adj_var_cm_per_order - fixed_cost
    night_margin_per_order = (night_margin_total / retained_orders) if retained_orders > 0 else None
    orders_per_active_sn = retained_orders / (n_stores * nights_per_store)

    if adj_var_cm_per_order > 0:
        min_orders_for_be = fixed_cost / adj_var_cm_per_order
        min_retention_pct_for_be = 100.0 * min_orders_for_be / cf_orders_4
    else:
        min_orders_for_be = None
        min_retention_pct_for_be = None

    return {
        "city": city,
        "n_stores": int(n_stores),
        "retention_pct": float(retention_pct),
        "extra_rider_cost": float(extra_rider_cost),
        "cf_orders_baseline": cf_orders_4,
        "cf_total_cm_baseline": round(cf_total_cm_4, 2),
        "retained_orders": round(retained_orders, 1),
        "base_var_cm_per_order": round(base_var_cm_per_order, 4),
        "adj_var_cm_per_order": round(adj_var_cm_per_order, 4),
        "fixed_store_cost": round(fixed_cost, 2),
        "night_margin_total": round(night_margin_total, 2),
        "night_margin_per_order": round(night_margin_per_order, 2) if night_margin_per_order is not None else None,
        "orders_per_active_store_night": round(orders_per_active_sn, 2),
        "min_orders_for_be": round(min_orders_for_be, 1) if min_orders_for_be is not None else None,
        "min_retention_pct_for_be": round(min_retention_pct_for_be, 2) if min_retention_pct_for_be is not None else None,
    }
