"""Zippto Night Owl — Streamlit Dashboard (Day vs Night Theme).

Cosmetic presentation layer over compact processed Parquet files in dashboard/data/
plus reports/cfo_memo.md and reports/ai_log.md as single sources of truth.
Zero dependency on raw CSVs, DuckDB, external images, or extra packages.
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

# ---------------------------------------------------------------------------
# Night Owl Design Tokens — Coral (Day) vs Deep Teal (Night) & Navy Headings
# ---------------------------------------------------------------------------
DAY_CORAL = "#EA580C"       # Primary Day series / border / accent
DAY_TEXT = "#C2410C"        # High-contrast coral label text on #F8FAFC / #FFFFFF
DAY_ROW_BG = "#FFF7ED"      # Subtle warm coral tint for M2 Day table rows
DAY_ROW_INK = "#7C2D12"     # High-contrast ink on Day table rows

NIGHT_TEAL = "#0F766E"      # Primary Night series / banner accent / chips
NIGHT_DEEP = "#0F766E"      # Deep teal Night verdict card background
NIGHT_INK = "#FFFFFF"       # Crisp white text on #0F766E (5.47:1 AA+)
NIGHT_MUTED = "#CCFBF1"     # Pale mint label on #0F766E (5.0:1 AA)
NIGHT_ROW_BG = "#F0FDFA"    # Subtle cool teal tint for M2 Night table rows
NIGHT_ROW_INK = "#134E4A"   # High-contrast ink on Night table rows

NAVY = "#0F172A"            # Headings and banner background
CARD_BG = "#F8FAFC"         # Very light grey cards
SLATE_SUB = "#475569"
GRID_COLOR = "#E2E8F0"
ZERO_LINE = "#64748B"
FONT_FAMILY = "Inter, Segoe UI, Arial, sans-serif"

# Single-line inline SVGs (zero indentation, zero blank lines, zero external images)
OWL_ICON_PATH = DASH_DIR / "owl_icon.png"
OWL_SVG = '<svg width="46" height="46" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><rect x="1" y="1" width="46" height="46" rx="12" fill="#1E293B" stroke="#334155" stroke-width="1"/><path d="M12 12L21 17L14 25Z" fill="#115E59"/><path d="M36 12L27 17L34 25Z" fill="#115E59"/><ellipse cx="24" cy="27" rx="12.5" ry="13.5" fill="#0F766E"/><ellipse cx="24" cy="33" rx="7.2" ry="6" fill="#149488"/><circle cx="18.6" cy="23.5" r="5.6" fill="#99F6E4"/><circle cx="29.4" cy="23.5" r="5.6" fill="#99F6E4"/><circle cx="18.6" cy="23.5" r="4.4" fill="#F8FAFC"/><circle cx="29.4" cy="23.5" r="4.4" fill="#F8FAFC"/><circle cx="19" cy="23.5" r="2.2" fill="#0F172A"/><circle cx="29.8" cy="23.5" r="2.2" fill="#0F172A"/><circle cx="19.8" cy="22.6" r="0.8" fill="#FFFFFF"/><circle cx="30.6" cy="22.6" r="0.8" fill="#FFFFFF"/><path d="M21.6 27.6H26.4L24 32.6Z" fill="#EA580C"/></svg>'
SUN_SVG = '<svg width="24" height="24" viewBox="0 0 28 28" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><circle cx="14" cy="14" r="5.5" fill="#EA580C"/><g stroke="#EA580C" stroke-width="2" stroke-linecap="round"><line x1="14" y1="2.5" x2="14" y2="5.5"/><line x1="14" y1="22.5" x2="14" y2="25.5"/><line x1="2.5" y1="14" x2="5.5" y2="14"/><line x1="22.5" y1="14" x2="25.5" y2="14"/><line x1="5.8" y1="5.8" x2="8" y2="8"/><line x1="20" y1="20" x2="22.2" y2="22.2"/><line x1="22.2" y1="5.8" x2="20" y2="8"/><line x1="8" y1="20" x2="5.8" y2="22.2"/></g></svg>'
MOON_SVG = '<svg width="22" height="22" viewBox="0 0 28 28" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><path d="M21.5 17.8A9 9 0 0 1 10.2 6.5a9 9 0 1 0 11.3 11.3Z" fill="#CCFBF1"/></svg>'

st.set_page_config(
    page_title="Zippto Night Owl",
    page_icon=str(OWL_ICON_PATH) if OWL_ICON_PATH.exists() else "🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

THEME_CSS = (
    "<style>"
    f".stApp{{background-color:#FFFFFF;color:{NAVY};}}"
    "section[data-testid=\"stSidebar\"]{background-color:#F8FAFC;border-right:1px solid #E2E8F0;}"
    ".block-container{padding-top:4.5rem;padding-bottom:2.5rem;max-width:1280px;}"
    "header[data-testid=\"stHeader\"]{background-color:rgba(255,255,255,0.94);}"
    f"h1,h2,h3,h4{{font-family:{FONT_FAMILY};color:{NAVY};letter-spacing:-0.01em;}}"
    f"span[data-baseweb=\"tag\"]{{background-color:{NIGHT_TEAL}!important;color:#FFFFFF!important;border-radius:6px!important;}}"
    "span[data-baseweb=\"tag\"] span{color:#FFFFFF!important;}"
    "span[data-baseweb=\"tag\"] svg{fill:#FFFFFF!important;}"
    f".night-banner{{background-color:{NAVY};background-image:radial-gradient(1.3px 1.3px at 14% 26%,rgba(255,255,255,0.45) 50%,transparent 100%),radial-gradient(1px 1px at 30% 68%,rgba(153,246,228,0.45) 50%,transparent 100%),radial-gradient(1.4px 1.4px at 56% 22%,rgba(255,255,255,0.45) 50%,transparent 100%),radial-gradient(1px 1px at 74% 62%,rgba(153,246,228,0.38) 50%,transparent 100%),radial-gradient(1.5px 1.5px at 88% 30%,rgba(255,237,213,0.5) 50%,transparent 100%),radial-gradient(1px 1px at 94% 74%,rgba(255,255,255,0.4) 50%,transparent 100%);border-radius:12px;padding:1.1rem 1.4rem;margin-bottom:0.9rem;border:1px solid #1E293B;display:flex;align-items:center;gap:0.9rem;}}"
    f".banner-title{{color:#FFFFFF;font-size:1.7rem;font-weight:700;line-height:1.15;margin:0;font-family:{FONT_FAMILY};}}"
    ".banner-sub{color:#CBD5E1;font-size:0.88rem;margin:0.25rem 0 0 0;}"
    f".verdict-card{{border-radius:12px;padding:1.05rem 1.25rem;margin-bottom:0.75rem;font-family:{FONT_FAMILY};}}"
    f".day-card{{background-color:{CARD_BG};border:1.5px solid {DAY_CORAL};border-top:5px solid {DAY_CORAL};color:{NAVY};}}"
    f".night-card{{background-color:{NIGHT_DEEP};border:1.5px solid {NIGHT_DEEP};border-top:5px solid #0D9488;color:{NIGHT_INK};}}"
    ".card-head{display:flex;align-items:center;gap:0.5rem;font-size:0.78rem;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;}"
    f".day-card .card-head{{color:{DAY_TEXT};}}"
    f".night-card .card-head{{color:{NIGHT_MUTED};}}"
    ".card-value{font-size:2rem;font-weight:800;margin:0.3rem 0 0.15rem 0;line-height:1.1;}"
    f".day-card .card-value{{color:{NAVY};}}"
    f".night-card .card-value{{color:{NIGHT_INK};}}"
    ".card-meta{font-size:0.84rem;margin:0;}"
    f".day-card .card-meta{{color:{SLATE_SUB};}}"
    f".night-card .card-meta{{color:{NIGHT_MUTED};}}"
    f"div[data-testid=\"stMetric\"]{{background-color:{CARD_BG};border:1px solid {GRID_COLOR};border-top:3px solid {NIGHT_TEAL};border-radius:10px;padding:0.8rem 0.9rem;min-height:108px;color:{NAVY};}}"
    f"div[data-testid=\"stMetricLabel\"] p{{font-size:0.75rem;font-weight:700;text-transform:uppercase;letter-spacing:0.04em;color:{SLATE_SUB};}}"
    f"div[data-testid=\"stMetricValue\"]{{font-size:1.42rem;font-weight:700;color:{NAVY};}}"
    f"button[data-baseweb=\"tab\"]{{padding:0.5rem 0.7rem;font-size:0.84rem;font-weight:600;color:{NAVY};}}"
    f"button[data-baseweb=\"tab\"][aria-selected=\"true\"]{{color:{NIGHT_TEAL};}}"
    f"div[data-baseweb=\"tab-highlight\"]{{background-color:{NIGHT_TEAL};}}"
    "</style>"
)
st.markdown(THEME_CSS, unsafe_allow_html=True)


def apply_chart_theme(fig: go.Figure, height: int = 355) -> go.Figure:
    """Uniform white card canvas so charts stay crisp with navy text and teal/coral series."""
    fig.update_layout(
        font=dict(family=FONT_FAMILY, color=NAVY, size=12),
        title_font=dict(family=FONT_FAMILY, color=NAVY, size=13.5),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        height=height,
        margin=dict(l=48, r=20, t=48, b=46),
        legend=dict(
            orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1.0,
            title_text="", font=dict(color=NAVY, size=11),
        ),
        coloraxis_colorbar=dict(title="CM / Ord (₹)", tickfont=dict(color=NAVY)),
    )
    fig.update_xaxes(showgrid=False, linecolor=GRID_COLOR, tickfont=dict(color=SLATE_SUB), title_font=dict(color=NAVY))
    fig.update_yaxes(showgrid=True, gridcolor="#F1F5F9", linecolor=GRID_COLOR, tickfont=dict(color=SLATE_SUB), title_font=dict(color=NAVY))
    return fig


def sanitize_markdown_for_app(md_text: str) -> str:
    """Keep https:// links clickable; convert local/file/relative links to plain text."""
    def _repl(m: re.Match) -> str:
        label, target = m.group(1), m.group(2).strip()
        if target.startswith(("http://", "https://")):
            return m.group(0)
        return label
    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _repl, md_text)


# Display-only column labels & formatting (zero mutation of underlying data)
COL_LABELS: dict[str, str] = {
    "city": "City",
    "store_id": "Store",
    "hour_ist": "Hour (IST)",
    "hour_band": "Hour Band",
    "orders": "Orders",
    "gmv": "GMV (₹)",
    "aov": "AOV (₹)",
    "gmv_per_order": "GMV / Order (₹)",
    "discount_per_order": "Discount / Order (₹)",
    "goods_margin_22_per_order": "22% Goods Margin / Ord (₹)",
    "delivery_fee_per_order": "Delivery Fee / Ord (₹)",
    "net_revenue_per_order": "Net Revenue / Ord (₹)",
    "rider_cost_per_order": "Rider Cost / Ord (₹)",
    "packaging_cost_per_order": "Packaging / Ord (₹)",
    "store_cost_per_order": "Store Cost / Ord (₹)",
    "fixed_store_cost": "Fixed Store Cost (₹)",
    "var_cm": "Variable CM (₹)",
    "night_store_cost": "Night Store Cost (₹)",
    "total_cm": "Total CM (₹)",
    "cm_per_order": "CM / Order (₹)",
    "margin_per_order": "Margin / Order (₹)",
    "margin_positive": "Margin Positive?",
    "repeat_rate_pct": "Repeat Rate (%)",
    "on_time_pct": "On-Time (%)",
    "refund_rate_gmv_pct": "Refund Rate (%)",
    "retained_orders": "Retained Orders",
    "orders_per_active_store_night": "Orders / Active Store-Night",
    "night_margin_total": "Night Margin (₹)",
    "night_margin_per_order": "Night Margin / Order (₹)",
    "min_retention_pct_for_be": "Min. Retention for BE (%)",
    "actual_ord_per_sn": "Actual Ord / Store-Night",
    "actual_total_cm": "Actual CM (₹)",
    "actual_cm_per_order": "Actual CM / Ord (₹)",
    "cf_orders_no_waiver": "No-Waiver Orders",
    "cf_ord_per_sn": "No-Waiver Ord / Store-Night",
    "be_ord_per_sn_at_25_fee": "Break-Even Ord / Store-Night",
    "gap_vs_be_ord_per_sn": "Gap vs Break-Even",
    "cf_var_cm_per_order": "No-Waiver Var. CM / Ord (₹)",
    "cf_total_cm": "No-Waiver CM (₹)",
    "cf_cm_per_order": "No-Waiver CM / Ord (₹)",
    "waiver_removal_gain_inr": "Modelled Gain (₹)",
    "pct_of_actual_loss_caused_by_waiver": "Share of Loss (%)",
    "cf_total_cm_sens_22": "No-Waiver CM 22% Sens (₹)",
    "cf_cm_per_order_sens_22": "No-Waiver CM / Ord 22% Sens (₹)",
    "metric": "Metric",
    "control_mean": "Control Mean",
    "treatment_mean": "Free Delivery Mean",
    "abs_diff": "Difference (T − C)",
    "ci95_low": "95% CI Low",
    "ci95_high": "95% CI High",
    "lift_pct": "Lift (%)",
    "p_value": "p-value",
    "significant_5pct": "Significant (5%)",
    "note": "Notes",
    "specification": "Specification",
    "coef": "Estimate (T − C)",
    "se_hc3": "Std. Error (HC3)",
    "r_squared": "R²",
    "period": "Period",
    "day_night_band": "Band",
    "experiment_group": "Experiment Group",
    "delivery_fee": "Delivery Fee (₹)",
    "pct_within_cell": "Share (%)",
    "step_order": "Step",
    "step_name": "Pipeline Step",
    "row_count": "Rows",
    "rows_removed": "Rows Removed",
    "notes": "Notes",
    "issue_id": "ID",
    "issue": "Issue",
    "rows_affected": "Rows Affected",
    "fix_and_impact": "Fix & Impact",
    "q_num": "Q#",
    "question": "Question",
    "answer": "Answer",
    "sql_query": "SQL Query",
    "band": "Band",
    "gmv_per_ord": "GMV / Order (₹)",
    "discount_per_ord": "Discount / Ord (₹)",
    "net_rev_per_ord": "Net Revenue / Ord (₹)",
    "rider_per_ord": "Rider / Ord (₹)",
    "pkg_per_ord": "Packaging / Ord (₹)",
    "store_cost_per_ord": "Store Cost / Ord (₹)",
    "cm_pre_store_per_ord": "Var. CM / Ord (₹)",
    "cm_headline_per_ord": "CM / Order (₹)",
    "cm_headline_total": "Total CM (₹)",
    "cm_sens22_per_ord": "CM / Ord 22% Sens (₹)",
    "cm_sens100_per_ord": "CM / Ord 100% Sens (₹)",
    "week_num": "Week",
    "night_opu_ctrl": "Control Ord / User",
    "night_opu_trt": "Free Deliv Ord / User",
    "total_cm_diff_per_user": "Total CM Diff / User (₹)",
    "group": "Group",
    "users": "Users",
    "pre_day_orders_per_user": "Pre Day Ord / User",
    "post_day_orders_per_user": "Post Day Ord / User",
    "delta_day_orders": "Δ Day Ord / User",
    "pre_day_gmv_per_user": "Pre Day GMV / User (₹)",
    "post_day_gmv_per_user": "Post Day GMV / User (₹)",
    "delta_day_gmv": "Δ Day GMV / User (₹)",
    "no_waiver_4wk": "No-Waiver 4-Wk Orders",
    "with_waiver_4wk": "With-Waiver 4-Wk Orders",
    "no_waiver_ord_per_sn": "No-Waiver Ord / Store-Night",
    "with_waiver_ord_per_sn": "With-Waiver Ord / Store-Night",
    "scenario": "Scenario",
    "close_at": "Close At (IST)",
    "dropped_hours": "Dropped Hours",
    "orders_lost": "Orders Lost",
    "pct_of_night_orders_lost": "% Night Ord Lost",
    "margin_lost_before_store_cost": "Margin Lost Pre-Store (₹)",
    "var_cm_per_lost_order": "Var. CM / Lost Ord (₹)",
    "store_nights": "Store-Nights",
    "store_cost_saving_per_sn_be": "Save / Store-Night for BE (₹)",
    "pct_of_2300_store_cost": "% of ₹2,300 Cost",
}

INR_COLS = {
    "gmv", "aov", "gmv_per_order", "discount_per_order", "goods_margin_22_per_order",
    "delivery_fee_per_order", "net_revenue_per_order", "rider_cost_per_order",
    "packaging_cost_per_order", "store_cost_per_order", "fixed_store_cost",
    "var_cm", "night_store_cost", "total_cm", "cm_per_order", "margin_per_order",
    "night_margin_total", "night_margin_per_order", "actual_total_cm", "actual_cm_per_order",
    "cf_var_cm_per_order", "cf_total_cm", "cf_cm_per_order", "waiver_removal_gain_inr",
    "cf_total_cm_sens_22", "cf_cm_per_order_sens_22", "delivery_fee",
    "gmv_per_ord", "discount_per_ord", "net_rev_per_ord", "rider_per_ord",
    "pkg_per_ord", "store_cost_per_ord", "cm_pre_store_per_ord", "cm_headline_per_ord",
    "cm_headline_total", "cm_sens22_per_ord", "cm_sens100_per_ord",
    "total_cm_diff_per_user", "pre_day_gmv_per_user", "post_day_gmv_per_user", "delta_day_gmv",
    "margin_lost_before_store_cost", "var_cm_per_lost_order", "store_cost_saving_per_sn_be",
}
BIG_INR_COLS = {
    "gmv", "var_cm", "night_store_cost", "total_cm", "fixed_store_cost",
    "night_margin_total", "actual_total_cm", "cf_total_cm", "waiver_removal_gain_inr",
    "cf_total_cm_sens_22", "cm_headline_total", "margin_lost_before_store_cost",
}
PCT_COLS = {
    "repeat_rate_pct", "on_time_pct", "refund_rate_gmv_pct", "min_retention_pct_for_be",
    "pct_of_actual_loss_caused_by_waiver", "lift_pct", "pct_within_cell",
    "pct_of_night_orders_lost", "pct_of_2300_store_cost",
}
INT_COLS = {"orders", "retained_orders", "row_count", "rows_removed", "rows_affected", "actual_orders", "users", "store_nights"}


def show_table(df: pd.DataFrame, tint_band: bool = False) -> None:
    """Render DataFrame with readable business labels, ₹ separators, and % formats."""
    if df is None or len(df) == 0:
        st.dataframe(df, width="stretch", hide_index=True)
        return
    disp = df.copy()
    rename_map = {}
    for c in disp.columns:
        if c in INT_COLS and pd.api.types.is_numeric_dtype(disp[c]):
            disp[c] = disp[c].apply(lambda v: "—" if pd.isna(v) else f"{int(round(float(v))):,}")
        elif c in INR_COLS and pd.api.types.is_numeric_dtype(disp[c]):
            big = c in BIG_INR_COLS
            disp[c] = disp[c].apply(
                lambda v, b=big: "—" if pd.isna(v) else (f"₹{float(v):,.0f}" if b else f"₹{float(v):,.2f}")
            )
        elif c == "pct_of_actual_loss_caused_by_waiver" and pd.api.types.is_numeric_dtype(disp[c]):
            disp[c] = disp[c].apply(
                lambda v: "—" if pd.isna(v) else ("turns profitable" if float(v) > 100.0 else f"{float(v):.2f}%")
            )
        elif c in PCT_COLS and pd.api.types.is_numeric_dtype(disp[c]):
            disp[c] = disp[c].apply(lambda v: "—" if pd.isna(v) else f"{float(v):.2f}%")
        elif c == "p_value" and pd.api.types.is_numeric_dtype(disp[c]):
            disp[c] = disp[c].apply(lambda v: "—" if pd.isna(v) else (f"{float(v):.2e}" if float(v) < 1e-4 else f"{float(v):.4f}"))
        elif pd.api.types.is_float_dtype(disp[c]):
            disp[c] = disp[c].apply(lambda v: "—" if pd.isna(v) else (f"{float(v):,.4f}" if abs(float(v)) < 10 and not float(v).is_integer() else f"{float(v):,.2f}"))
        rename_map[c] = COL_LABELS.get(c, c.replace("_", " ").title())
    disp = disp.rename(columns=rename_map)

    if tint_band and "Hour Band" in disp.columns:
        def _tint(row):
            if "Night" in str(row["Hour Band"]):
                return [f"background-color: {NIGHT_ROW_BG}; color: {NIGHT_ROW_INK};"] * len(row)
            return [f"background-color: {DAY_ROW_BG}; color: {DAY_ROW_INK};"] * len(row)
        st.dataframe(disp.style.apply(_tint, axis=1), width="stretch", hide_index=True)
    else:
        st.dataframe(disp, width="stretch", hide_index=True)


MARGIN_LABELS = {
    "headline": "Headline (0% refund deduction)",
    "sens_22": "22% refund deduction",
    "sens_100": "100% refund deduction",
}


@st.cache_data(show_spinner=False)
def get_data() -> dict[str, pd.DataFrame]:
    return load_dashboard_bundle()


def fmt_inr(val: float | None, decimals: int = 0, show_plus: bool = False) -> str:
    if val is None or pd.isna(val):
        return "—"
    sign = "−" if val < 0 else ("+" if (show_plus and val > 0) else "")
    av = abs(val)
    if av >= 1e7:
        return f"{sign}₹{av / 1e7:,.2f} Cr"
    if av >= 1e5 and decimals == 0:
        return f"{sign}₹{av / 1e5:,.2f} L"
    return f"{sign}₹{av:,.{decimals}f}"


def fmt_pct(val: float | None) -> str:
    if val is None or pd.isna(val):
        return "—"
    return f"{val:.2f}%"


data = get_data()
orders_df = data["orders"]
cal_df = data["store_night_calendar"]

# ---------------------------------------------------------------------------
# Compact Sidebar Filters (All selected by default; identical filter logic)
# ---------------------------------------------------------------------------
st.sidebar.markdown("### Filters")
st.sidebar.caption("All options selected by default. Adjust to slice KPIs and charts.")

selected_cities = st.sidebar.multiselect("City", options=list(ALL_CITIES), default=list(ALL_CITIES))
selected_hour_bands = st.sidebar.multiselect(
    "Hour Band (IST)",
    options=list(ALL_HOUR_BANDS),
    default=list(ALL_HOUR_BANDS),
    help="04:00–06:00 IST has 0 delivered orders (stores closed).",
)
selected_weeks = st.sidebar.multiselect(
    "Week (W1–W8 pre · W9–W16 post)",
    options=list(ALL_WEEKS),
    default=list(range(9, 17)),
    format_func=lambda w: f"W{w} ({'Pre' if w < 9 else 'Post'})",
)
selected_exp_groups = st.sidebar.multiselect(
    "Experiment Group",
    options=list(ALL_EXP_GROUPS),
    default=list(ALL_EXP_GROUPS),
    format_func=lambda g: "Free Delivery" if g == "free_delivery" else "Control",
)
margin_mode = st.sidebar.radio(
    "Margin Basis",
    options=list(MARGIN_LABELS.keys()),
    format_func=lambda k: MARGIN_LABELS[k],
    index=0,
)

with st.sidebar.expander("Night Store Cost Rules"):
    st.markdown(
        """
        - **Pre-launch (W1–W8) or Day-only:** ₹0 night store cost.
        - **Post-launch Night + both groups + hours 00–03:** exact fixed cost (`₹2,300 × store-nights`, incl. zero-order nights).
        - **Single experiment group or partial night hours:** pro-rata share (`₹2,300 / store-night orders`). Accounting allocation, not a causal saving.
        """
    )
st.sidebar.caption("Source: compact Parquet (`dashboard/data/`). No raw CSVs.")

# ---------------------------------------------------------------------------
# Navy Header Banner + Inline Owl Mark (single flat string — never a code block)
# ---------------------------------------------------------------------------
banner_html = (
    '<div class="night-banner">'
    + OWL_SVG
    + '<div>'
    + '<p class="banner-title">Zippto Night Owl</p>'
    + '<p class="banner-sub">Day vs Night Unit Economics &amp; Fee-Waiver Experiment · 3 Aug – 22 Nov 2026 (16 weeks, IST) · Night launch: 28 Sep 2026 (W9)</p>'
    + '</div>'
    + '</div>'
)
st.markdown(banner_html, unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Side-by-Side Day (Coral on #F8FAFC) vs Night (Deep Teal) Verdict Cards
# ---------------------------------------------------------------------------
ue_headline = compute_hour_band_city_ue(orders_df, cal_df, margin_mode="headline")
day_ue = ue_headline[ue_headline["hour_band"] != "00:00-04:00 (Night)"]
night_ue = ue_headline[ue_headline["hour_band"] == "00:00-04:00 (Night)"]
day_orders_tot = int(day_ue["orders"].sum())
day_cm_tot = float(day_ue["total_cm"].sum())
day_cm_po = day_cm_tot / day_orders_tot
night_orders_tot = int(night_ue["orders"].sum())
night_cm_tot = float(night_ue["total_cm"].sum())
night_cm_po = night_cm_tot / night_orders_tot

day_card_html = (
    '<div class="verdict-card day-card">'
    + '<div class="card-head">'
    + SUN_SVG
    + '<span>Day · 06:00–24:00 IST · Since launch, all cities</span></div>'
    + f'<div class="card-value">{fmt_inr(day_cm_po, 2, show_plus=True)} per order</div>'
    + f'<p class="card-meta">Margin-positive · {day_orders_tot:,} orders · Total CM {fmt_inr(day_cm_tot, 0, show_plus=True)} (headline)</p>'
    + '</div>'
)
night_card_html = (
    '<div class="verdict-card night-card">'
    + '<div class="card-head">'
    + MOON_SVG
    + '<span>Night · 00:00–04:00 IST · Since launch, all cities</span></div>'
    + f'<div class="card-value">{fmt_inr(night_cm_po, 2, show_plus=True)} per order</div>'
    + f'<p class="card-meta">Margin-negative · {night_orders_tot:,} orders · Total CM {fmt_inr(night_cm_tot, 0, show_plus=True)} (headline)</p>'
    + '</div>'
)

vc1, vc2 = st.columns(2)
with vc1:
    st.markdown(day_card_html, unsafe_allow_html=True)
with vc2:
    st.markdown(night_card_html, unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# 24-Hour Strip — Orders by Hour (IST), 00:00–04:00 shaded as Night
# ---------------------------------------------------------------------------
post_orders = orders_df[orders_df["is_post_launch"]]
hr_counts = (
    pd.DataFrame({"hour_ist": list(range(24))})
    .merge(post_orders.groupby("hour_ist", as_index=False).size().rename(columns={"size": "orders"}), on="hour_ist", how="left")
)
hr_counts["orders"] = hr_counts["orders"].fillna(0).astype(int)
hr_counts["band"] = hr_counts["hour_ist"].apply(lambda h: "Night" if h < 4 else ("Closed" if h < 6 else "Day"))

fig_24 = go.Figure()
for band_name, color in [("Night", NIGHT_TEAL), ("Day", DAY_CORAL)]:
    sub = hr_counts[hr_counts["band"] == band_name]
    fig_24.add_trace(go.Bar(
        x=sub["hour_ist"], y=sub["orders"], name=band_name,
        marker_color=color,
        hovertemplate="Hour %{x:02d}:00 IST<br>Orders: %{y:,}<extra>" + band_name + "</extra>",
    ))
fig_24.add_vrect(
    x0=-0.5, x1=3.5, fillcolor=NIGHT_TEAL, opacity=0.10, layer="below", line_width=0,
    annotation_text="Night (00:00–04:00)", annotation_position="top left",
    annotation_font=dict(color=NIGHT_TEAL, size=10.5),
)
fig_24.add_annotation(
    x=4.5, y=max(hr_counts["orders"].max() * 0.14, 400), text="Closed",
    showarrow=False, font=dict(color=SLATE_SUB, size=10),
)
fig_24.update_layout(
    title="24-Hour Order Distribution — Since Launch, All Cities (IST)",
    xaxis_title="Hour of Day (IST)",
    yaxis_title="Delivered Orders (count)",
    barmode="overlay",
    yaxis_range=[0, max(float(hr_counts["orders"].max()) * 1.18, 1000.0)],
)
fig_24.update_xaxes(tickmode="linear", tick0=0, dtick=1, range=[-0.6, 23.6])
st.plotly_chart(apply_chart_theme(fig_24, height=235), width="stretch")

# ---------------------------------------------------------------------------
# Six Clean Rounded KPI Cards (Filtered)
# ---------------------------------------------------------------------------
filtered = filter_orders(orders_df, selected_cities, selected_hour_bands, selected_weeks, selected_exp_groups)
kpis = compute_kpis(
    orders_df, cal_df, selected_cities, selected_hour_bands, selected_weeks, selected_exp_groups, margin_mode=margin_mode
)

if kpis["orders"] == 0:
    st.error("No orders match the current filter selection. Adjust one or more filters in the sidebar.")

c1, c2, c3, c4, c5, c6 = st.columns(6)
c1.metric("Orders", f"{kpis['orders']:,}")
c2.metric("GMV", fmt_inr(kpis["gmv"]))
c3.metric("AOV", fmt_inr(kpis["aov"], decimals=2))
c4.metric(
    "Margin / Order",
    fmt_inr(kpis["margin_per_order"], decimals=2),
    delta=f"Total: {fmt_inr(kpis['total_cm'])}" if kpis["orders"] > 0 else None,
)
c5.metric(
    "Repeat Rate*",
    fmt_pct(kpis["repeat_rate_pct"]),
    help="Distinct customers with ≥2 delivered orders ÷ distinct customers with ≥1 delivered order in the active filter slice.",
)
c6.metric("On-Time %", fmt_pct(kpis["on_time_pct"]))

st.caption(
    f"`*` **Repeat rate:** customers with ≥2 orders ÷ customers with ≥1 order in active filters "
    f"({kpis['repeat_customers']:,} / {kpis['unique_customers']:,}). "
    f"**Refund rate (GMV):** {fmt_pct(kpis['refund_rate_gmv_pct'])} · "
    f"**Night store cost applied:** {fmt_inr(kpis['night_store_cost'], 0)} ({kpis['store_cost_note']})"
)

st.write("")

# ---------------------------------------------------------------------------
# Tabs (short names with M1–M7 labels)
# ---------------------------------------------------------------------------
tab_memo, tab_overview, tab_drill, tab_exp, tab_whatif, tab_dq, tab_ai, tab_ask = st.tabs([
    "M6 Memo",
    "M2 & M5 Overview",
    "M5 Drill-Down",
    "M4 Experiment",
    "What-If",
    "M1 & M3 Data",
    "M7 AI Log",
    "Guided Q&A",
])

# === TAB 1: M6 CFO Memo ===
with tab_memo:
    memo_path = REPORTS_DIR / "cfo_memo.md"
    if memo_path.exists():
        st.markdown(sanitize_markdown_for_app(memo_path.read_text(encoding="utf-8")))
    else:
        st.error("reports/cfo_memo.md not found.")
    st.write("")
    pdf_path = REPORTS_DIR / "zippto_report.pdf"
    if pdf_path.exists():
        st.download_button(
            "Download Full Report PDF (M1–M7 + Bonus)",
            data=pdf_path.read_bytes(),
            file_name="zippto_report.pdf",
            mime="application/pdf",
        )

# === TAB 2: M2 Unit Economics & M5 Overview ===
with tab_overview:
    if len(filtered) == 0:
        st.warning("Select non-empty filters to view trend charts.")
    else:
        col_l, col_r = st.columns(2)
        wk_grp = (
            filtered.groupby(["week_num", "day_night_band"], as_index=False)
            .agg(orders=("gmv", "size"), gmv=("gmv", "sum"))
        )
        wk_grp["Band"] = wk_grp["day_night_band"].str.title()
        fig_wk = px.bar(
            wk_grp, x="week_num", y="orders", color="Band",
            barmode="stack", title="Delivered Orders by Week",
            labels={"week_num": "Week Number", "orders": "Delivered Orders (count)"},
            color_discrete_map={"Day": DAY_CORAL, "Night": NIGHT_TEAL},
        )
        fig_wk.update_xaxes(dtick=1)
        col_l.plotly_chart(apply_chart_theme(fig_wk), width="stretch")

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
                    wk_cm_rows.append({"week_num": int(wk), "Band": band.title(), "margin_per_order": km["margin_per_order"]})
        wk_cm_df = pd.DataFrame(wk_cm_rows)
        fig_cm = px.line(
            wk_cm_df, x="week_num", y="margin_per_order", color="Band",
            markers=True, title=f"Margin / Order by Week ({MARGIN_LABELS[margin_mode].split(' (')[0]})",
            labels={"week_num": "Week Number", "margin_per_order": "Contribution Margin / Order (₹)"},
            color_discrete_map={"Day": DAY_CORAL, "Night": NIGHT_TEAL},
        )
        fig_cm.add_hline(y=0, line_dash="dash", line_color=ZERO_LINE, line_width=1.2)
        fig_cm.update_xaxes(dtick=1)
        col_r.plotly_chart(apply_chart_theme(fig_cm), width="stretch")

        st.subheader("Filtered Summary by City")
        city_tbl = compute_grouped_metrics(
            filtered, cal_df, "city", selected_cities, selected_hour_bands, selected_weeks, selected_exp_groups, margin_mode=margin_mode
        )
        show_table(city_tbl)

        st.subheader("Unit Economics Bridge (Per Order, Active Filter Selection)")
        n = kpis["orders"]
        gm22 = float((filtered["gmv"] - filtered["discount"]).sum() * 0.22) / n
        fee_po = float(filtered["delivery_fee"].sum()) / n
        rider_po = -float(filtered["rider_cost"].sum()) / n
        pkg_po = -float(filtered["packaging_cost"].sum()) / n
        sc_po = -kpis["night_store_cost"] / n
        ref_adj_po = (kpis["var_cm"] / n) - (gm22 + fee_po + rider_po + pkg_po)
        x_vals = ["22% Goods Margin", "Delivery Fee", "Refund Adj.", "Rider Cost", "Packaging", "Night Store Cost", "CM / Order"]
        y_vals = [gm22, fee_po, ref_adj_po, rider_po, pkg_po, sc_po, kpis["margin_per_order"]]
        measures = ["relative", "relative", "relative", "relative", "relative", "relative", "total"]
        fig_wf = go.Figure(go.Waterfall(
            orientation="v", measure=measures, x=x_vals, y=y_vals,
            text=[f"₹{v:+.2f}" if m == "relative" else f"₹{v:.2f}" for v, m in zip(y_vals, measures)],
            textposition="outside",
            increasing=dict(marker=dict(color=DAY_CORAL)),
            decreasing=dict(marker=dict(color=NIGHT_TEAL)),
            totals=dict(marker=dict(color=NAVY)),
            connector=dict(line=dict(color=GRID_COLOR, width=1)),
        ))
        fig_wf.update_layout(title="Per-Order Contribution Margin Waterfall (₹)", yaxis_title="₹ per Order", showlegend=False)
        st.plotly_chart(apply_chart_theme(fig_wf, height=385), width="stretch")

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
            f"**Is night delivery margin-positive? No.** Under {MARGIN_LABELS[margin_mode]}, "
            f"night orders lose **{fmt_inr(n_cm_po, 2)}/order** ({fmt_inr(n_cm_tot, 0)} total) — "
            f"**{n_pos} of 4 cities** are margin-positive at the current blended fee. "
            f"Under the ₹25 no-waiver model, only **Bengaluru** turns positive (+₹7.90/order)."
        )
    else:
        st.success(f"**Is night delivery margin-positive? Yes.** Overall night CM = **{fmt_inr(n_cm_po, 2)}/order**.")
    st.caption(
        "Warm coral rows = Day bands; Soft teal rows = Night band (00:00–04:00 IST). "
        "Bridge: GMV − discount → 22% goods margin + delivery fee = net revenue − rider cost − ₹7 packaging − ₹2,300/store-night store cost = CM/order."
    )
    show_table(m2_tbl, tint_band=True)

# === TAB 3: M5 Drill-Down (City → Store → Hour) ===
with tab_drill:
    st.subheader("M5 — Drill-Down: City → Store → Hour")
    if len(filtered) == 0:
        st.warning("No data in current filter selection.")
    else:
        city_summary = compute_grouped_metrics(
            filtered, cal_df, "city", selected_cities, selected_hour_bands, selected_weeks, selected_exp_groups, margin_mode=margin_mode
        )
        fig_c = px.bar(
            city_summary.sort_values("margin_per_order"),
            x="city", y="margin_per_order", color="margin_per_order",
            color_continuous_scale=[[0.0, NIGHT_TEAL], [0.5, "#E2E8F0"], [1.0, DAY_CORAL]],
            color_continuous_midpoint=0,
            title="Step 1 — City Contribution Margin per Order (₹)",
            labels={"city": "City", "margin_per_order": "Margin / Order (₹)"},
            text_auto=".2f",
        )
        fig_c.add_hline(y=0, line_dash="dash", line_color=ZERO_LINE, line_width=1.2)
        st.plotly_chart(apply_chart_theme(fig_c, height=330), width="stretch")

        drill_city = st.selectbox("Select City to inspect Stores", options=sorted(filtered["city"].unique()))
        f_city = filtered[filtered["city"] == drill_city]
        store_summary = compute_grouped_metrics(
            f_city, cal_df, "store_id", [drill_city], selected_hour_bands, selected_weeks, selected_exp_groups, margin_mode=margin_mode
        )
        col_s1, col_s2 = st.columns([3, 2])
        fig_s = px.bar(
            store_summary.sort_values("margin_per_order"),
            x="store_id", y="margin_per_order", color="margin_per_order",
            color_continuous_scale=[[0.0, NIGHT_TEAL], [0.5, "#E2E8F0"], [1.0, DAY_CORAL]],
            color_continuous_midpoint=0,
            title=f"Step 2 — Stores in {drill_city}: Margin per Order (₹)",
            labels={"store_id": "Store ID", "margin_per_order": "Margin / Order (₹)"},
            text_auto=".2f",
        )
        fig_s.add_hline(y=0, line_dash="dash", line_color=ZERO_LINE, line_width=1.2)
        col_s1.plotly_chart(apply_chart_theme(fig_s, height=330), width="stretch")
        with col_s2:
            show_table(store_summary[["store_id", "orders", "aov", "margin_per_order", "on_time_pct"]])

        drill_store = st.selectbox("Select Store to inspect Hourly Profile", options=sorted(f_city["store_id"].unique()))
        f_store = f_city[f_city["store_id"] == drill_store]
        st.caption("At the hour level, night store cost is allocated pro-rata per order across night hours (₹2,300 / store-night orders).")
        hour_summary = compute_grouped_metrics(
            f_store, cal_df, "hour_ist", [drill_city], selected_hour_bands, selected_weeks, selected_exp_groups, margin_mode=margin_mode
        )
        hour_summary["Band"] = hour_summary["hour_ist"].apply(lambda h: "Night" if h < 4 else "Day")
        col_h1, col_h2 = st.columns([3, 2])
        fig_h = px.bar(
            hour_summary, x="hour_ist", y="orders", color="Band",
            color_discrete_map={"Day": DAY_CORAL, "Night": NIGHT_TEAL},
            title=f"Step 3 — Hourly Orders at {drill_store} (IST)",
            labels={"hour_ist": "Hour of Day (IST)", "orders": "Delivered Orders (count)"},
        )
        fig_h.update_xaxes(dtick=1)
        col_h1.plotly_chart(apply_chart_theme(fig_h, height=330), width="stretch")
        with col_h2:
            show_table(hour_summary[["hour_ist", "orders", "aov", "margin_per_order", "on_time_pct"]])

# === TAB 4: M4 Experiment ===
with tab_exp:
    st.subheader("M4 — Night Free-Delivery Experiment & Counterfactual")
    st.info(
        "**Scope Limitation:** Both Free Delivery and Control had access to night delivery. "
        "This A/B test isolates the causal effect of the **₹25 fee waiver** — not whether night delivery "
        "itself builds a habit or adds net-new orders vs daytime. All estimates use all **42,000 assigned users**."
    )
    diag = data["exp_diagnostics"].iloc[0]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Assigned Users", f"{int(diag['total_assigned_users']):,}")
    m2.metric("SRM p-value", f"{diag['srm_p_value']:.4f}", delta="PASS (balanced)" if diag["srm_p_value"] >= 0.05 else "FAIL")
    m3.metric("City Balance p-value", f"{diag['city_balance_p_value']:.4f}", delta="PASS" if diag["city_balance_p_value"] >= 0.05 else "FAIL")
    m4.metric("Novelty Trend p-value", f"{diag['novelty_interaction_p_value']:.2e}", delta="Fading lift")

    col_e1, col_e2 = st.columns(2)
    wk_exp = data["exp_weekly"]
    ci_lo_pct = wk_exp["ci95_low"] / wk_exp["night_opu_ctrl"] * 100.0
    ci_hi_pct = wk_exp["ci95_high"] / wk_exp["night_opu_ctrl"] * 100.0
    fig_nov = go.Figure()
    fig_nov.add_trace(go.Scatter(
        x=wk_exp["week_num"], y=wk_exp["night_lift_pct"],
        error_y=dict(
            type="data", symmetric=False,
            array=ci_hi_pct - wk_exp["night_lift_pct"],
            arrayminus=wk_exp["night_lift_pct"] - ci_lo_pct,
        ),
        mode="lines+markers+text", text=[f"{v:+.1f}%" for v in wk_exp["night_lift_pct"]],
        textposition="top center", name="Night Lift % (95% CI)",
        line=dict(color=NIGHT_TEAL, width=2.5),
        marker=dict(color=NAVY, size=7),
    ))
    fig_nov.add_hline(y=0, line_dash="dash", line_color=ZERO_LINE, line_width=1.2)
    fig_nov.update_layout(
        title="Weekly Novelty-Effect Check (W9–W16)",
        xaxis_title="Week Number", yaxis_title="Lift vs Control (%)",
    )
    fig_nov.update_xaxes(dtick=1)
    col_e1.plotly_chart(apply_chart_theme(fig_nov), width="stretch")

    cf_df = data["counterfactual"]
    cf_plot = cf_df[cf_df["city"] != "ALL CITIES"].melt(
        id_vars="city", value_vars=["actual_cm_per_order", "cf_cm_per_order"],
        var_name="Scenario", value_name="cm_per_order",
    )
    cf_plot["Scenario"] = cf_plot["Scenario"].map({
        "actual_cm_per_order": "Actual (50% waived)",
        "cf_cm_per_order": "No-Waiver Model (₹25)",
    })
    fig_cf = px.bar(
        cf_plot, x="city", y="cm_per_order", color="Scenario", barmode="group",
        title="Night CM / Order: Actual vs No-Waiver Model (₹25)",
        labels={"city": "City", "cm_per_order": "Contribution Margin / Order (₹)"},
        color_discrete_map={"Actual (50% waived)": NIGHT_TEAL, "No-Waiver Model (₹25)": DAY_CORAL},
        text_auto=".2f",
    )
    fig_cf.add_hline(y=0, line_dash="dash", line_color=ZERO_LINE, line_width=1.2)
    col_e2.plotly_chart(apply_chart_theme(fig_cf), width="stretch")

    st.subheader("Core Effects: Conversion, Frequency, AOV & Margin (95% CIs & p-values)")
    eff_df = data["exp_effects"]

    def _pick(col_name: str):
        return eff_df[(eff_df["column"] == col_name) & (~eff_df["metric"].str.endswith("*"))].iloc[0]

    r_conv = _pick("post_night_converted")
    r_freq = eff_df[eff_df["metric"].str.startswith("Night frequency")].iloc[0]
    r_aov = eff_df[eff_df["metric"].str.startswith("Night AOV")].iloc[0]
    r_tcm = _pick("post_total_var_cm_headline")
    e1, e2, e3, e4 = st.columns(4)
    e1.metric("Night Conversion (ITT)", f"{r_conv['abs_diff']*100:+.2f} pp", delta=f"95% CI [{r_conv['ci95_low']*100:+.2f}, {r_conv['ci95_high']*100:+.2f}] pp · p={r_conv['p_value']:.3f}")
    e2.metric("Night Frequency (buyers*)", f"{r_freq['abs_diff']:+.3f} ord", delta=f"95% CI [{r_freq['ci95_low']:+.3f}, {r_freq['ci95_high']:+.3f}] · p={r_freq['p_value']:.2e}")
    e3.metric("Night AOV (orders*)", f"₹{r_aov['abs_diff']:+.2f}", delta=f"95% CI [₹{r_aov['ci95_low']:+.2f}, ₹{r_aov['ci95_high']:+.2f}] · p={r_aov['p_value']:.3f}")
    e4.metric("Total Margin / User (ITT)", f"₹{r_tcm['abs_diff']:+.2f}", delta=f"95% CI [₹{r_tcm['ci95_low']:+.2f}, ₹{r_tcm['ci95_high']:+.2f}] · p={r_tcm['p_value']:.4f}")
    st.caption("`*` Frequency and AOV are conditional on buying/ordering (diagnostic, not causal ITT). Total Margin / User uses all 42,000 assigned users.")

    st.subheader("Full ITT Treatment Effects (All 42,000 Assigned Users)")
    show_table(eff_df[["metric", "control_mean", "treatment_mean", "abs_diff", "ci95_low", "ci95_high", "lift_pct", "p_value", "significant_5pct", "note"]])

    if "exp_balance" in data:
        st.subheader("Randomisation Check: Pre-Launch Balance Tests (W1–W8)")
        show_table(data["exp_balance"][["metric", "control_mean", "treatment_mean", "abs_diff", "ci95_low", "ci95_high", "p_value", "significant_5pct", "note"]])

    if "exp_compliance" in data:
        st.subheader("Fee-Waiver Compliance Check")
        show_table(data["exp_compliance"])

    st.subheader("Robustness Check: Covariate-Adjusted OLS (HC3 Robust SEs)")
    show_table(data["exp_robustness"][["specification", "coef", "se_hc3", "ci95_low", "ci95_high", "p_value", "r_squared"]])

    st.subheader("No-Waiver Counterfactual by City (₹25 Fee)")
    show_table(cf_df[[
        "city", "actual_ord_per_sn", "actual_total_cm", "cf_ord_per_sn",
        "be_ord_per_sn_at_25_fee", "cf_total_cm", "cf_cm_per_order", "pct_of_actual_loss_caused_by_waiver",
    ]])

# === TAB 5: What Would Have to Be True? ===
with tab_whatif:
    st.subheader("What Would Have to Be True? — Night Store Consolidation (₹25 Counterfactual)")
    st.warning(
        "**Assumptions — NOT measured:** % of orders retained and extra rider cost per order are "
        "user-supplied assumptions, not measured from the data. This dataset contains **no store locations, "
        "coordinates, or delivery distances**, so it cannot predict how many orders move if stores close. "
        "Baseline: 4 stores, 100% retention, ₹0 extra rider cost equals the exact 8-week ₹25 counterfactual."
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
        be_label, be_delta = "Infeasible", "Variable CM ≤ ₹0"
    elif min_ret > 100.0:
        be_label, be_delta = f"{min_ret:.1f}%", "Above 100% (cannot break even)"
    else:
        be_label = f"{min_ret:.1f}%"
        be_delta = "Feasible" if wi_retention >= min_ret else f"{min_ret - wi_retention:.1f} pp short"

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Night Margin (8 wks, ₹25)", fmt_inr(sc["night_margin_total"], 0), delta=f"vs 4-store CF: {fmt_inr(sc['night_margin_total'] - sc['cf_total_cm_baseline'], 0)}")
    k2.metric("Night Margin / Order", fmt_inr(sc["night_margin_per_order"], 2))
    k3.metric("Min. Retention for Break-Even", be_label, delta=be_delta)
    k4.metric("Orders / Active Store-Night", f"{sc['orders_per_active_store_night']:.2f}")

    st.caption(
        f"Baseline 4-store ₹25 counterfactual for **{wi_city}**: {sc['cf_orders_baseline']:,.1f} orders, "
        f"{fmt_inr(sc['cf_total_cm_baseline'], 2)} night margin, ₹{sc['base_var_cm_per_order']:.2f} variable CM/order. "
        f"Active fixed store cost at {wi_stores} store(s): {fmt_inr(sc['fixed_store_cost'], 0)} (`{wi_stores} × 56 × ₹2,300`)."
    )

    ret_grid = list(range(0, 101, 2))
    curve_cm = [
        compute_store_consolidation_scenario(data["counterfactual"], wi_city, wi_stores, rp, wi_extra_rider)["night_margin_total"]
        for rp in ret_grid
    ]
    fig_wi = go.Figure()
    fig_wi.add_trace(go.Scatter(
        x=ret_grid, y=curve_cm, mode="lines", name="Night Margin (₹)",
        line=dict(color=NIGHT_TEAL, width=2.5),
    ))
    fig_wi.add_hline(y=0, line_dash="dash", line_color=ZERO_LINE, line_width=1.2)
    fig_wi.add_trace(go.Scatter(
        x=[wi_retention], y=[sc["night_margin_total"]], mode="markers",
        marker=dict(size=12, color=DAY_CORAL, line=dict(color=NAVY, width=1.5)),
        name="Selected Assumption",
    ))
    if min_ret is not None and 0 <= min_ret <= 100:
        fig_wi.add_vline(
            x=min_ret, line_dash="dot", line_color=SLATE_SUB,
            annotation_text=f"BE: {min_ret:.1f}%", annotation_position="top left",
        )
    fig_wi.update_layout(
        title=f"{wi_city}: Night Margin vs Orders Retained ({wi_stores} store(s), +₹{wi_extra_rider}/order rider cost)",
        xaxis_title="Baseline ₹25 Orders Retained (%)",
        yaxis_title="8-Week Night Contribution Margin (₹)",
    )
    st.plotly_chart(apply_chart_theme(fig_wi, height=370), width="stretch")

    st.subheader(f"All 4 Cities at {wi_stores} Store(s), {wi_retention}% Retention, +₹{wi_extra_rider}/Order")
    all_rows = [
        compute_store_consolidation_scenario(data["counterfactual"], c, wi_stores, wi_retention, wi_extra_rider)
        for c in ALL_CITIES
    ]
    show_table(pd.DataFrame(all_rows)[[
        "city", "retained_orders", "orders_per_active_store_night", "fixed_store_cost",
        "night_margin_total", "night_margin_per_order", "min_retention_pct_for_be",
    ]])

    st.divider()
    st.subheader("Should Night Delivery Close Earlier? (01:00, 02:00, or 03:00 IST)")
    st.warning(
        "**Data limitation & assumption:** Store-cost savings from shorter night hours are **not** in the data "
        "(`₹2,300` is a flat store-night cost). This analysis assumes orders in dropped hours are **lost** "
        "(not shifted earlier) and all earlier/daytime orders are **unaffected**."
    )
    if "bonus_early_close" in data:
        ec_df = data["bonus_early_close"]
        ec_scen = st.radio(
            "Fee scenario",
            options=["No-Waiver ₹25 Model", "Current Fees (blended)"],
            horizontal=True,
            key="ec_scenario",
        )
        ec_sub = ec_df[ec_df["scenario"] == ec_scen].copy()
        ec_all = ec_sub[ec_sub["city"] == "ALL CITIES"].set_index("close_at")
        e1, e2, e3 = st.columns(3)
        for col_obj, hr_lbl in [(e1, "03:00"), (e2, "02:00"), (e3, "01:00")]:
            r = ec_all.loc[hr_lbl]
            col_obj.metric(
                f"Close at {hr_lbl} (drop {r['dropped_hours']})",
                f"₹{float(r['store_cost_saving_per_sn_be']):,.2f} / SN",
                delta=f"{float(r['pct_of_2300_store_cost']):.1f}% of ₹2,300 · {float(r['orders_lost']):,.0f} ord lost",
            )
        fig_ec = px.bar(
            ec_sub[ec_sub["city"] != "ALL CITIES"],
            x="city", y="store_cost_saving_per_sn_be", color="close_at", barmode="group",
            title=f"Store-Cost Saving Needed per Store-Night to Break Even ({ec_scen})",
            labels={"city": "City", "store_cost_saving_per_sn_be": "Min. Saving / Store-Night (₹)", "close_at": "Close At"},
            color_discrete_map={"03:00": NIGHT_TEAL, "02:00": DAY_CORAL, "01:00": NAVY},
            text_auto=".0f",
        )
        st.plotly_chart(apply_chart_theme(fig_ec, height=340), width="stretch")
        show_table(ec_sub[[
            "close_at", "dropped_hours", "city", "orders_lost", "pct_of_night_orders_lost",
            "margin_lost_before_store_cost", "var_cm_per_lost_order", "store_nights",
            "store_cost_saving_per_sn_be", "pct_of_2300_store_cost",
        ]])
        st.caption(
            "Every night hour (00:00–03:00) earns positive variable margin before fixed store cost. "
            "Closing earlier breaks even only if shorter hours save at least the ₹/store-night shown above."
        )
    else:
        st.info("Run `python src/early_close_analysis.py` to generate early-close data.")

# === TAB 6: M1 Data Quality & M3 12 Questions ===
with tab_dq:
    st.subheader("M1 — Row-Count Reconciliation Waterfall")
    show_table(data["dq_waterfall"])
    st.subheader("M1 — Data Quality Issues & Fixes")
    show_table(data["dq_issues"])
    st.subheader("M3 — The 12 Business Questions & Exact SQL")
    show_table(data["questions"])

# === TAB 7: M7 AI Judgment Log ===
with tab_ai:
    ai_path = REPORTS_DIR / "ai_log.md"
    if ai_path.exists():
        st.markdown(sanitize_markdown_for_app(ai_path.read_text(encoding="utf-8")))
    else:
        st.error("reports/ai_log.md not found.")

# === TAB 8: Guided Question Tool ===
with tab_ask:
    st.subheader("Guided Question Tool (Verified Questions Only)")
    st.caption(
        "This is a guided question tool, not a chat AI. A typed question is answered only if it exactly "
        "matches one of the 21 verified questions (or a hand-checked alias) after normalising case, punctuation, "
        "and spaces. Otherwise it refuses and offers up to 3 closest verified questions as buttons."
    )

    all_vqs = list_verified_questions()
    dd_options = ["— Select a verified question —"] + [f"{vq.question_id}: {vq.canonical_question}" for vq in all_vqs]
    selected_dd = st.selectbox("Browse all 21 verified questions", options=dd_options, key="guided_q_dropdown")

    query_text = st.text_input(
        "Or type an exact verified question (or alias such as q1, q12)",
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
            show_table(res["table"])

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
