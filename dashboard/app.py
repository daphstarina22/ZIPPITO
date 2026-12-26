"""Zippto Night Owl — Streamlit Dashboard (M5).

Reads ONLY compact processed Parquet files from dashboard/data/ so it deploys
directly on Streamlit Community Cloud with zero dependency on raw CSVs or DuckDB.

Run locally:
    streamlit run dashboard/app.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

DASH_DIR = Path(__file__).resolve().parent
REPO_ROOT = DASH_DIR.parent
REPORTS_DIR = REPO_ROOT / "reports"
if str(DASH_DIR) not in sys.path:
    sys.path.insert(0, str(DASH_DIR))

from ask_data import answer_question, list_verified_questions, run_verified_question
from metrics import (
    ALL_CITIES,
    ALL_EXP_GROUPS,
    ALL_HOUR_BANDS,
    ALL_WEEKS,
    compute_grouped_metrics,
    compute_hour_band_city_ue,
    compute_kpis,
    compute_store_consolidation_scenario,
    filter_orders,
    load_dashboard_bundle,
)


def sanitize_markdown_for_app(md_text: str) -> str:
    """Keep https:// links clickable; convert local/file/relative links to plain text."""
    def _repl(m: re.Match) -> str:
        label, target = m.group(1), m.group(2).strip()
        if target.startswith(("http://", "https://")):
            return m.group(0)
        return label
    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _repl, md_text)

st.set_page_config(
    page_title="Zippto Night Owl — Analytics Dashboard",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

MARGIN_LABELS = {
    "headline": "Headline (0% refund deduction — cost_sheet.json)",
    "sens_22": "Sensitivity: 22% refund deduction",
    "sens_100": "Sensitivity: 100% refund deduction",
}


@st.cache_data(show_spinner=False)
def get_data() -> dict[str, pd.DataFrame]:
    return load_dashboard_bundle()


def fmt_inr(val: float | None, decimals: int = 0) -> str:
    if val is None or pd.isna(val):
        return "—"
    if abs(val) >= 1e7:
        return f"₹{val / 1e7:,.2f} Cr"
    if abs(val) >= 1e5 and decimals == 0:
        return f"₹{val / 1e5:,.2f} L"
    return f"₹{val:,.{decimals}f}"


def fmt_pct(val: float | None) -> str:
    if val is None or pd.isna(val):
        return "—"
    return f"{val:.2f}%"


data = get_data()
orders_df = data["orders"]
cal_df = data["store_night_calendar"]

# ---------------------------------------------------------------------------
# Sidebar Filters
# ---------------------------------------------------------------------------
st.sidebar.title("🦉 Filters")

selected_cities = st.sidebar.multiselect(
    "City",
    options=list(ALL_CITIES),
    default=list(ALL_CITIES),
)

selected_hour_bands = st.sidebar.multiselect(
    "Hour Band (IST)",
    options=list(ALL_HOUR_BANDS),
    default=list(ALL_HOUR_BANDS),
    help="04:00–06:00 has 0 delivered orders (stores closed).",
)

selected_weeks = st.sidebar.multiselect(
    "Week (W1–W8 pre-launch, W9–W16 post-launch)",
    options=list(ALL_WEEKS),
    default=list(range(9, 17)),
    format_func=lambda w: f"W{w} ({'Pre' if w < 9 else 'Post'})",
)

selected_exp_groups = st.sidebar.multiselect(
    "Experiment Group",
    options=list(ALL_EXP_GROUPS),
    default=list(ALL_EXP_GROUPS),
)

margin_mode = st.sidebar.radio(
    "Margin Definition",
    options=list(MARGIN_LABELS.keys()),
    format_func=lambda k: MARGIN_LABELS[k],
    index=0,
)

with st.sidebar.expander("Night Store Cost Rules (read me)"):
    st.markdown(
        """
        - **Pre-launch (W1–W8) or Day-only bands:** `₹0` night store cost.
        - **Post-launch Night + both groups + all night hours (00–03):**
          Exact fixed cost from `store_night_calendar`
          (`₹2,300 × night-enabled store-nights`, incl. zero-order nights).
        - **Single experiment group or partial night hours:**
          Pro-rata allocated cost (`₹2,300 / store-night orders`).
          This is an **accounting allocation**, NOT a causal saving.
        """
    )

st.sidebar.caption("Data: compact Parquet built by `python src/build.py` (no raw CSVs).")

# ---------------------------------------------------------------------------
# Header & Core Filtered KPIs
# ---------------------------------------------------------------------------
st.title("Zippto Night Owl — Operations & Unit Economics")
st.caption(
    "Cleaned IST delivered orders | Launch: **28 Sep 2026 (W9)** | "
    "Night = **00:00–04:00 IST** | Powered by pre-built Parquet from DuckDB SQL."
)

filtered = filter_orders(orders_df, selected_cities, selected_hour_bands, selected_weeks, selected_exp_groups)
kpis = compute_kpis(
    orders_df, cal_df, selected_cities, selected_hour_bands, selected_weeks, selected_exp_groups, margin_mode=margin_mode
)

# Prominent dynamic store-cost disclosure banner
if kpis["store_cost_mode"] == "pro_rata_allocated":
    st.warning(f"**Night store cost mode — Pro-rata allocated:** {kpis['store_cost_note']}")
elif kpis["store_cost_mode"] == "calendar_fixed":
    st.info(f"**Night store cost mode — Exact fixed calendar:** {kpis['store_cost_note']}")
else:
    st.info(f"**Night store cost mode — None:** {kpis['store_cost_note']}")

if kpis["orders"] == 0:
    st.error("No orders match the current filter selection. Adjust one or more filters in the sidebar.")

c1, c2, c3, c4, c5, c6 = st.columns(6)
c1.metric("Orders", f"{kpis['orders']:,}")
c2.metric("GMV", fmt_inr(kpis["gmv"]))
c3.metric("AOV (GMV/order)", fmt_inr(kpis["aov"], decimals=2))
c4.metric(
    "Margin / Order",
    fmt_inr(kpis["margin_per_order"], decimals=2),
    delta=f"Total CM: {fmt_inr(kpis['total_cm'])}" if kpis["orders"] > 0 else None,
    delta_color="normal",
)
c5.metric(
    "Repeat Rate*",
    fmt_pct(kpis["repeat_rate_pct"]),
    help="Customers with ≥2 delivered orders ÷ customers with ≥1 delivered order within the CURRENT filtered selection.",
)
c6.metric("On-Time %", fmt_pct(kpis["on_time_pct"]))

st.caption(
    f"\\***Repeat rate definition:** `distinct customers with ≥2 delivered orders ÷ distinct customers with ≥1 delivered order` "
    f"**within the currently selected filters** ({kpis['repeat_customers']:,} / {kpis['unique_customers']:,} customers). "
    f"Refund rate (GMV): **{fmt_pct(kpis['refund_rate_gmv_pct'])}** | Night store cost applied: **{fmt_inr(kpis['night_store_cost'], decimals=0)}**."
)

# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------
tab_memo, tab_overview, tab_drill, tab_exp, tab_whatif, tab_dq, tab_ai, tab_ask = st.tabs([
    "CFO Memo (M6)",
    "Overview & M2 (M5)",
    "Drill-Down (M5)",
    "Experiment (M4)",
    "What Would Have to Be True?",
    "Data Quality (M1) & 12 Qs (M3)",
    "AI Judgment (M7)",
    "Guided Question Tool",
])

# === TAB 1: CFO Memo (M6 — single source of truth from reports/cfo_memo.md) ===
with tab_memo:
    memo_path = REPORTS_DIR / "cfo_memo.md"
    if memo_path.exists():
        st.markdown(sanitize_markdown_for_app(memo_path.read_text(encoding="utf-8")))
    else:
        st.error("reports/cfo_memo.md not found.")
    pdf_path = REPORTS_DIR / "zippto_report.pdf"
    if pdf_path.exists():
        st.download_button(
            "Download Full Report PDF (M1–M7 + Bonus)",
            data=pdf_path.read_bytes(),
            file_name="zippto_report.pdf",
            mime="application/pdf",
        )

# === TAB 2: Overview & M2 Unit Economics ===
with tab_overview:
    if len(filtered) == 0:
        st.warning("Select non-empty filters to view trend charts.")
    else:
        col_l, col_r = st.columns(2)
        wk_grp = (
            filtered.groupby(["week_num", "day_night_band"], as_index=False)
            .agg(orders=("gmv", "size"), gmv=("gmv", "sum"))
        )
        fig_wk = px.bar(
            wk_grp, x="week_num", y="orders", color="day_night_band",
            barmode="stack", title="Orders by Week & Day/Night Band",
            labels={"week_num": "Week", "orders": "Delivered Orders", "day_night_band": "Band"},
            color_discrete_map={"night": "#1f4e78", "day": "#f2a900"},
        )
        fig_wk.update_xaxes(dtick=1)
        col_l.plotly_chart(fig_wk, width="stretch")

        # Weekly margin/order chart
        wk_cm_rows = []
        for wk in sorted(filtered["week_num"].unique()):
            for band in sorted(filtered["day_night_band"].unique()):
                sub_bands = ["00:00-04:00 (Night)"] if band == "night" else [b for b in selected_hour_bands if b != "00:00-04:00 (Night)"]
                if not sub_bands:
                    continue
                km = compute_kpis(
                    orders_df, cal_df, selected_cities, sub_bands, [int(wk)], selected_exp_groups, margin_mode=margin_mode
                )
                if km["orders"] > 0:
                    wk_cm_rows.append({"week_num": int(wk), "day_night_band": band, "margin_per_order": km["margin_per_order"], "orders": km["orders"]})
        wk_cm_df = pd.DataFrame(wk_cm_rows)
        fig_cm = px.line(
            wk_cm_df, x="week_num", y="margin_per_order", color="day_night_band",
            markers=True, title=f"Margin per Order by Week ({MARGIN_LABELS[margin_mode].split(' (')[0]})",
            labels={"week_num": "Week", "margin_per_order": "CM / Order (₹)", "day_night_band": "Band"},
            color_discrete_map={"night": "#1f4e78", "day": "#2e8b57"},
        )
        fig_cm.add_hline(y=0, line_dash="dash", line_color="red")
        fig_cm.update_xaxes(dtick=1)
        col_r.plotly_chart(fig_cm, width="stretch")

        # City summary comparison
        st.subheader("Filtered Summary by City")
        city_tbl = compute_grouped_metrics(
            filtered, cal_df, "city", selected_cities, selected_hour_bands, selected_weeks, selected_exp_groups, margin_mode=margin_mode
        )
        st.dataframe(city_tbl, width="stretch", hide_index=True)

        # Simple P&L Waterfall for currently filtered selection
        st.subheader("Unit Economics Bridge (Per Order, Filtered Selection)")
        n = kpis["orders"]
        gm22 = float((filtered["gmv"] - filtered["discount"]).sum() * 0.22) / n
        fee_po = float(filtered["delivery_fee"].sum()) / n
        rider_po = -float(filtered["rider_cost"].sum()) / n
        pkg_po = -float(filtered["packaging_cost"].sum()) / n
        sc_po = -kpis["night_store_cost"] / n
        ref_adj_po = (kpis["var_cm"] / n) - (gm22 + fee_po + rider_po + pkg_po)
        x_vals = ["22% Goods Margin", "Delivery Fee", "Refund Adj", "Rider Cost", "Packaging", "Night Store Cost", "CM / Order"]
        y_vals = [gm22, fee_po, ref_adj_po, rider_po, pkg_po, sc_po, kpis["margin_per_order"]]
        measures = ["relative", "relative", "relative", "relative", "relative", "relative", "total"]
        fig_wf = go.Figure(go.Waterfall(
            orientation="v", measure=measures, x=x_vals, y=y_vals,
            text=[f"₹{v:+.2f}" if m == "relative" else f"₹{v:.2f}" for v, m in zip(y_vals, measures)],
            textposition="outside",
        ))
        fig_wf.update_layout(title="Per-Order Contribution Margin Waterfall (₹)", height=400, showlegend=False)
        st.plotly_chart(fig_wf, width="stretch")

    # Always-visible M2 Unit Economics table (post-launch W9-W16, Hour Band x City)
    st.divider()
    st.subheader("M2 — Unit Economics: Hour Band × City (Post-Launch W9–W16)")
    m2_tbl = compute_hour_band_city_ue(orders_df, cal_df, margin_mode=margin_mode)
    m2_night = m2_tbl[m2_tbl["hour_band"] == "00:00-04:00 (Night)"]
    n_pos = int((m2_night["cm_per_order"] > 0).sum())
    n_ord_tot = int(m2_night["orders"].sum())
    n_cm_tot = float(m2_night["total_cm"].sum())
    n_cm_po = n_cm_tot / n_ord_tot if n_ord_tot > 0 else 0.0
    if n_cm_po <= 0:
        st.error(
            f"**Is night delivery margin-positive? No.** Under `{MARGIN_LABELS[margin_mode].split(' (')[0]}`, "
            f"night orders lose **{fmt_inr(n_cm_po, decimals=2)}/order** ({fmt_inr(n_cm_tot, decimals=0)} total) — "
            f"**{n_pos} of 4 cities** are margin-positive at the current blended fee. "
            f"*(Under the ₹25 no-waiver model, only **Bengaluru** turns positive at +₹7.90/order — see the Experiment (M4) tab.)*"
        )
    else:
        st.success(f"**Is night delivery margin-positive? Yes.** Overall night CM = **{fmt_inr(n_cm_po, decimals=2)}/order**.")
    st.caption(
        "Full post-launch W9–W16 bridge per order: `GMV − discount → 22% goods margin + delivery fee = net revenue − rider cost − ₹7 packaging − ₹2,300/store-night store cost = CM/order`. "
        "Shown across all cities & both experiment groups (ignores sidebar city/week/group filters so fixed store cost stays exact); respects the Margin Definition toggle."
    )
    st.dataframe(m2_tbl, width="stretch", hide_index=True)

# === TAB 3: Drill-Down (City -> Store -> Hour) ===
with tab_drill:
    st.subheader("Interactive Drill-Down: City → Store → Hour")
    if len(filtered) == 0:
        st.warning("No data in current filter selection.")
    else:
        city_summary = compute_grouped_metrics(
            filtered, cal_df, "city", selected_cities, selected_hour_bands, selected_weeks, selected_exp_groups, margin_mode=margin_mode
        )
        fig_c = px.bar(
            city_summary.sort_values("margin_per_order"),
            x="city", y="margin_per_order", color="margin_per_order",
            color_continuous_scale="RdYlGn", color_continuous_midpoint=0,
            title="Step 1 — City Margin per Order (₹)", text_auto=".2f",
        )
        fig_c.add_hline(y=0, line_dash="dash", line_color="black")
        st.plotly_chart(fig_c, width="stretch")

        drill_city = st.selectbox("Select City to inspect Stores:", options=sorted(filtered["city"].unique()))
        f_city = filtered[filtered["city"] == drill_city]
        store_summary = compute_grouped_metrics(
            f_city, cal_df, "store_id", [drill_city], selected_hour_bands, selected_weeks, selected_exp_groups, margin_mode=margin_mode
        )
        col_s1, col_s2 = st.columns([3, 2])
        fig_s = px.bar(
            store_summary.sort_values("margin_per_order"),
            x="store_id", y="margin_per_order", color="margin_per_order",
            color_continuous_scale="RdYlGn", color_continuous_midpoint=0,
            title=f"Step 2 — Stores in {drill_city}: Margin per Order (₹)", text_auto=".2f",
        )
        fig_s.add_hline(y=0, line_dash="dash", line_color="black")
        col_s1.plotly_chart(fig_s, width="stretch")
        col_s2.dataframe(store_summary, width="stretch", hide_index=True)

        drill_store = st.selectbox("Select Store to inspect Hourly Profile:", options=sorted(f_city["store_id"].unique()))
        f_store = f_city[f_city["store_id"] == drill_store]
        st.caption("At the **hour** level, night store cost is allocated pro-rata per order across night hours (₹2,300 / store-night orders).")
        hour_summary = compute_grouped_metrics(
            f_store, cal_df, "hour_ist", [drill_city], selected_hour_bands, selected_weeks, selected_exp_groups, margin_mode=margin_mode
        )
        col_h1, col_h2 = st.columns([3, 2])
        fig_h = px.bar(
            hour_summary, x="hour_ist", y="orders", color="margin_per_order",
            color_continuous_scale="RdYlGn", color_continuous_midpoint=0,
            title=f"Step 3 — Hourly Orders & CM/Order at {drill_store} (IST)",
            labels={"hour_ist": "Hour (IST)", "orders": "Orders", "margin_per_order": "CM/Order (₹)"},
        )
        fig_h.update_xaxes(dtick=1)
        col_h1.plotly_chart(fig_h, width="stretch")
        col_h2.dataframe(hour_summary, width="stretch", hide_index=True)

# === TAB 3: Experiment & Counterfactual ===
with tab_exp:
    st.warning(
        "**Scope Limitation:** Both `free_delivery` and `control` had access to **night delivery**. "
        "This A/B test isolates the causal effect of the **₹25 fee waiver** — NOT whether night delivery "
        "itself builds a habit or adds net-new orders vs daytime. Experiment tables below always use the "
        "full **42,000 assigned users** (including zero-order users)."
    )
    diag = data["exp_diagnostics"].iloc[0]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Assigned Users", f"{int(diag['total_assigned_users']):,}")
    m2.metric("SRM Check p-value", f"{diag['srm_p_value']:.4f}", delta="PASS (no SRM)" if diag["srm_p_value"] >= 0.05 else "FAIL")
    m3.metric("City Balance p-value", f"{diag['city_balance_p_value']:.4f}", delta="PASS" if diag["city_balance_p_value"] >= 0.05 else "FAIL")
    m4.metric("Novelty Trend p-value", f"{diag['novelty_interaction_p_value']:.2e}", delta="Fading lift")

    col_e1, col_e2 = st.columns(2)
    wk_exp = data["exp_weekly"]
    # Compute 95% CI on % lift relative to control mean for clear visual uncertainty
    ci_lo_pct = (wk_exp["ci95_low"] / wk_exp["night_opu_ctrl"] * 100.0)
    ci_hi_pct = (wk_exp["ci95_high"] / wk_exp["night_opu_ctrl"] * 100.0)
    fig_nov = go.Figure()
    fig_nov.add_trace(go.Scatter(
        x=wk_exp["week_num"], y=wk_exp["night_lift_pct"],
        error_y=dict(
            type="data", symmetric=False,
            array=ci_hi_pct - wk_exp["night_lift_pct"],
            arrayminus=wk_exp["night_lift_pct"] - ci_lo_pct,
        ),
        mode="lines+markers+text", text=[f"{v:+.1f}%" for v in wk_exp["night_lift_pct"]],
        textposition="top center", name="Night Orders/User Lift % (95% CI)",
        line=dict(color="#1f4e78", width=3),
    ))
    fig_nov.add_hline(y=0, line_dash="dash", line_color="red")
    fig_nov.update_layout(
        title="Weekly Novelty-Effect Check (W9–W16): Lift Faded +31.9% → +3.7% (NS)",
        xaxis_title="Week", yaxis_title="% Lift (Free Delivery vs Control)", xaxis=dict(dtick=1),
    )
    col_e1.plotly_chart(fig_nov, width="stretch")

    cf_df = data["counterfactual"]
    cf_plot = cf_df[cf_df["city"] != "ALL CITIES"].melt(
        id_vars="city", value_vars=["actual_cm_per_order", "cf_cm_per_order"],
        var_name="scenario", value_name="cm_per_order",
    )
    cf_plot["scenario"] = cf_plot["scenario"].map({
        "actual_cm_per_order": "Actual (50% waived)",
        "cf_cm_per_order": "No-Waiver Counterfactual (₹25)",
    })
    fig_cf = px.bar(
        cf_plot, x="city", y="cm_per_order", color="scenario", barmode="group",
        title="Night CM/Order: Actual vs No-Waiver Counterfactual (All Pay ₹25)",
        labels={"cm_per_order": "CM / Night Order (₹)"}, text_auto=".2f",
    )
    fig_cf.add_hline(y=0, line_dash="dash", line_color="red")
    col_e2.plotly_chart(fig_cf, width="stretch")

    # Explicit 4 core M4 KPIs with 95% CIs & p-values
    st.subheader("M4 Core Effects: Conversion, Frequency, AOV & Margin (95% CIs & p-values)")
    eff_df = data["exp_effects"]
    def _pick(col_name: str, cond_only: bool = False):
        if cond_only:
            return eff_df[(eff_df["column"] == col_name) & (eff_df["metric"].str.endswith("*"))].iloc[0]
        return eff_df[(eff_df["column"] == col_name) & (~eff_df["metric"].str.endswith("*"))].iloc[0]
    r_conv = _pick("post_night_converted")
    r_freq = eff_df[eff_df["metric"].str.startswith("Night frequency")].iloc[0]
    r_aov = eff_df[eff_df["metric"].str.startswith("Night AOV")].iloc[0]
    r_tcm = _pick("post_total_var_cm_headline")
    e1, e2, e3, e4 = st.columns(4)
    e1.metric("Night Conversion (ITT)", f"{r_conv['abs_diff']*100:+.2f} pp", delta=f"95% CI [{r_conv['ci95_low']*100:+.2f}, {r_conv['ci95_high']*100:+.2f}] pp | p={r_conv['p_value']:.3f}")
    e2.metric("Night Frequency (buyers*)", f"{r_freq['abs_diff']:+.3f} ord", delta=f"95% CI [{r_freq['ci95_low']:+.3f}, {r_freq['ci95_high']:+.3f}] | p={r_freq['p_value']:.2e}")
    e3.metric("Night AOV (orders*)", f"₹{r_aov['abs_diff']:+.2f}", delta=f"95% CI [₹{r_aov['ci95_low']:+.2f}, ₹{r_aov['ci95_high']:+.2f}] | p={r_aov['p_value']:.3f}")
    e4.metric("TOTAL Margin / User (ITT)", f"₹{r_tcm['abs_diff']:+.2f}", delta=f"95% CI [₹{r_tcm['ci95_low']:+.2f}, ₹{r_tcm['ci95_high']:+.2f}] | p={r_tcm['p_value']:.4f}")
    st.caption("`*` Frequency and AOV are conditional on buying/ordering (diagnostic, not causal ITT). Total Margin / User uses all 42,000 assigned users.")

    st.subheader("ITT Treatment Effects — Full Table (All 42,000 Assigned Users)")
    st.dataframe(eff_df, width="stretch", hide_index=True)

    if "exp_balance" in data:
        st.subheader("Randomisation Check: Pre-Launch Balance Tests (Weeks 1–8)")
        st.dataframe(data["exp_balance"], width="stretch", hide_index=True)

    if "exp_compliance" in data:
        st.subheader("Fee-Waiver Compliance Check (100% Applied)")
        st.dataframe(data["exp_compliance"], width="stretch", hide_index=True)

    st.subheader("Robustness Check: Covariate-Adjusted OLS (HC3 Robust SEs)")
    st.dataframe(data["exp_robustness"], width="stretch", hide_index=True)

    st.subheader("No-Waiver Counterfactual by City")
    st.dataframe(cf_df, width="stretch", hide_index=True)

# === TAB 4: What Would Have to Be True? (Night-Store Consolidation) ===
with tab_whatif:
    st.subheader("What Would Have to Be True? — Night Store Consolidation (₹25 Fee Counterfactual)")
    st.warning(
        "**Assumptions — NOT measured:** `% of orders retained` and `extra rider cost per order` are "
        "user-supplied assumptions, **not measured from the data**. This dataset contains **no store locations, "
        "coordinates, or delivery distances**, so it cannot predict how many orders move if stores close. "
        "Baseline is the 8-week no-waiver counterfactual at ₹25 fee (`4 stores, 100% retention, ₹0 extra rider cost` = exact counterfactual)."
    )

    wc1, wc2, wc3 = st.columns(3)
    wi_city = wc1.selectbox("City", options=list(ALL_CITIES), index=2, key="wi_city")
    wi_stores = wc2.slider("Night-enabled stores (1–4)", min_value=1, max_value=4, value=4, step=1, key="wi_stores")
    wi_retention = wc3.slider("% of baseline orders retained", min_value=0, max_value=100, value=100, step=1, key="wi_retention")
    wi_extra_rider = st.slider("Extra rider cost per order (₹)", min_value=0, max_value=50, value=0, step=1, key="wi_extra_rider")

    sc = compute_store_consolidation_scenario(
        data["counterfactual"], wi_city, wi_stores, wi_retention, wi_extra_rider
    )
    min_ret = sc["min_retention_pct_for_be"]
    if min_ret is None:
        be_label = "Infeasible"
        be_delta = "Variable CM ≤ ₹0"
    elif min_ret > 100.0:
        be_label = f"{min_ret:.1f}%"
        be_delta = "Above 100% (cannot BE)"
    else:
        be_label = f"{min_ret:.1f}%"
        be_delta = "Feasible" if wi_retention >= min_ret else f"{min_ret - wi_retention:.1f} pp short"

    k1, k2, k3, k4 = st.columns(4)
    k1.metric(
        "Night Margin (8 wks, ₹25)",
        fmt_inr(sc["night_margin_total"], decimals=0),
        delta=f"vs 4-store CF: {fmt_inr(sc['night_margin_total'] - sc['cf_total_cm_baseline'], decimals=0)}",
    )
    k2.metric("Night Margin / Order", fmt_inr(sc["night_margin_per_order"], decimals=2))
    k3.metric("Min. % Orders Needed for BE", be_label, delta=be_delta)
    k4.metric("Orders / Active Store-Night", f"{sc['orders_per_active_store_night']:.2f}")

    st.caption(
        f"Baseline 4-store no-waiver counterfactual for **{wi_city}**: **{sc['cf_orders_baseline']:,.1f}** orders, "
        f"**{fmt_inr(sc['cf_total_cm_baseline'], decimals=2)}** night margin, "
        f"**₹{sc['base_var_cm_per_order']:.2f}** variable CM/order before fixed cost. "
        f"Active fixed store cost at **{wi_stores}** store(s): **{fmt_inr(sc['fixed_store_cost'], decimals=0)}** (`{wi_stores} × 56 × ₹2,300`)."
    )

    # Interactive break-even curve
    ret_grid = list(range(0, 101, 2))
    curve_cm = [
        compute_store_consolidation_scenario(data["counterfactual"], wi_city, wi_stores, rp, wi_extra_rider)["night_margin_total"]
        for rp in ret_grid
    ]
    fig_wi = go.Figure()
    fig_wi.add_trace(go.Scatter(
        x=ret_grid, y=curve_cm, mode="lines", name="Night Margin (₹)",
        line=dict(color="#1f4e78", width=3),
    ))
    fig_wi.add_hline(y=0, line_dash="dash", line_color="red")
    fig_wi.add_trace(go.Scatter(
        x=[wi_retention], y=[sc["night_margin_total"]], mode="markers",
        marker=dict(size=12, color="#d97706"), name="Your Assumption",
    ))
    if min_ret is not None and 0 <= min_ret <= 100:
        fig_wi.add_vline(
            x=min_ret, line_dash="dot", line_color="green",
            annotation_text=f"BE: {min_ret:.1f}%", annotation_position="top left",
        )
    fig_wi.update_layout(
        title=f"{wi_city}: Night Margin vs % Orders Retained ({wi_stores} store(s), +₹{wi_extra_rider}/order rider cost)",
        xaxis_title="% of Baseline ₹25 Orders Retained (assumption)",
        yaxis_title="8-Week Night Contribution Margin (₹)",
        height=380,
    )
    st.plotly_chart(fig_wi, width="stretch")

    st.subheader(f"All 4 Cities at {wi_stores} Store(s), {wi_retention}% Retention, +₹{wi_extra_rider}/Order Rider Cost")
    all_rows = [
        compute_store_consolidation_scenario(data["counterfactual"], c, wi_stores, wi_retention, wi_extra_rider)
        for c in ALL_CITIES
    ]
    st.dataframe(
        pd.DataFrame(all_rows)[[
            "city", "retained_orders", "orders_per_active_store_night", "fixed_store_cost",
            "night_margin_total", "night_margin_per_order", "min_retention_pct_for_be",
        ]],
        width="stretch",
        hide_index=True,
    )

# === TAB 5: Data Quality & 12 Qs ===
with tab_dq:
    st.subheader("M1 — Row-Count Reconciliation Waterfall")
    st.dataframe(data["dq_waterfall"], width="stretch", hide_index=True)
    st.subheader("M1 — Data Quality Issues & Fixes")
    st.dataframe(data["dq_issues"], width="stretch", hide_index=True)
    st.subheader("M3 — The 12 Business Questions & Exact SQL")
    st.dataframe(data["questions"], width="stretch", hide_index=True)

# === TAB 7: AI Judgment Log (M7 — single source of truth from reports/ai_log.md) ===
with tab_ai:
    ai_path = REPORTS_DIR / "ai_log.md"
    if ai_path.exists():
        st.markdown(sanitize_markdown_for_app(ai_path.read_text(encoding="utf-8")))
    else:
        st.error("reports/ai_log.md not found.")

# === TAB 8: Guided Question Tool (Exact Match Only — Zero API Key) ===
with tab_ask:
    st.subheader("Guided Question Tool (Verified Questions Only — No AI Guessing)")
    st.caption(
        "This is a **guided question tool**, not a chat AI. A typed question is answered **only** if it exactly "
        "matches one of the 21 verified questions (or a hand-checked alias) after normalising case, punctuation, "
        "and spaces. Otherwise it refuses and offers up to 3 closest verified questions as buttons."
    )

    all_vqs = list_verified_questions()
    dd_options = ["— Select a verified question —"] + [f"{vq.question_id}: {vq.canonical_question}" for vq in all_vqs]
    selected_dd = st.selectbox("Browse all 21 verified questions:", options=dd_options, key="guided_q_dropdown")

    query_text = st.text_input(
        "Or type an exact verified question (or alias like `q1`, `q12`):",
        placeholder="e.g., How many delivered orders are there after cleaning (all 16 weeks)?",
        key="ask_data_input",
    )

    def _render_verified_result(res: dict) -> None:
        st.markdown(f"#### Verified Question (`{res['question_id']}` — {res['category']})")
        st.info(f"**{res['canonical_question']}**")
        st.markdown(f"**Answer:** {res['answer']}")
        st.markdown(f"**Definition / Scope:** {res['definition']}")
        st.markdown("**Query:**")
        st.code(res["sql_query"], language="sql")
        if res["table"] is not None:
            st.dataframe(res["table"], width="stretch", hide_index=True)

    clicked_id = st.session_state.pop("guided_q_clicked", None)
    if clicked_id is not None:
        _render_verified_result(run_verified_question(clicked_id, data))
    elif query_text.strip():
        res = answer_question(query_text, data)
        if res["matched"]:
            _render_verified_result(res)
        else:
            st.warning(f"**{res['message']}** Choose a verified question below or from the dropdown above.")
            if res["suggestions"]:
                st.markdown("**Closest verified questions (click to run):**")
                for idx, sug in enumerate(res["suggestions"]):
                    if st.button(sug["canonical_question"], key=f"sug_btn_{idx}_{sug['question_id']}"):
                        st.session_state["guided_q_clicked"] = sug["question_id"]
                        st.rerun()
    elif selected_dd != dd_options[0]:
        sel_id = selected_dd.split(":", 1)[0]
        _render_verified_result(run_verified_question(sel_id, data))
