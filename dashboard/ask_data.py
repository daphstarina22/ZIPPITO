"""Deterministic, zero-API-key 'Ask the Data' engine for Zippto Night Owl.

Matches natural-language questions against a FIXED catalog of verified, tested
queries backed strictly by pre-computed Parquet files in dashboard/data/.
Never guesses, never calls an LLM or paid service, and explicitly refuses
out-of-scope questions while offering example prompts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable
import pandas as pd


# Words/topics strictly outside the dataset — always refuse immediately
OUT_OF_SCOPE_PATTERNS = [
    r"\b(blinkit|instamart|zepto|swiggy|zomato|amazon|bigbasket|competitor|market\s+share)\b",
    r"\b(weather|rain|monsoon|temperature|traffic|cricket|ipl|election|stock|share\s+price)\b",
    r"\b(sku|product|item|milk|bread|chips|snacks|ice\s+cream|category|categories|brand)\b",
    r"\b(email|phone|mobile|address|name\s+of\s+customer|pii|password|salary|ceo|founder|employee)\b",
    r"\b(2027|2028|2029|2030|next\s+year|long[\s-]term\s+forecast|5[\s-]year|q1\s+2027)\b",
    r"\b(cac|ltv|marketing\s+spend|ad\s+spend|roas|instagram|meta\s+ads|google\s+ads|app\s+rating|nps)\b",
    r"\b(joke|poem|recipe|capital\s+of|who\s+won|tell\s+me\s+a\s+story|translate)\b",
]


def _normalize(text: str) -> str:
    t = text.lower().strip()
    t = re.sub(r"[₹]", "inr ", t)
    t = re.sub(r"[^a-z0-9%\-\+\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


CITY_ALIASES: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

MONTH_PATTERN = re.compile(
    r"\b(january|jan|february|feb|march|mar|april|apr|may|june|jun|july|jul|"
    r"august|aug|september|sept|sep|october|oct|november|nov|december|dec)\b"
)


def detect_requested_filters(text: str) -> dict[str, list[str]]:
    """Detect all filter dimensions explicitly requested in a user question.

    Dimensions:
      - city: specific city names / aliases
      - period: pre_launch, post_launch, all_16_weeks, specific week(s), month(s), date(s), forecast window
      - band: night, day
      - hour: specific clock hour / sub-band (e.g. 2 am, 01:00, early morning, late evening)
      - exp_group: free_delivery, control
    """
    norm = _normalize(text)
    tokens = set(norm.split())
    filters: dict[str, list[str]] = {
        "city": [],
        "period": [],
        "band": [],
        "hour": [],
        "exp_group": [],
    }

    # 1. Cities
    found_cities: set[str] = set()
    for alias, canon in CITY_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", norm):
            found_cities.add(canon)
    if found_cities:
        filters["city"] = sorted(found_cities)

    # 2. Time periods
    periods: list[str] = []
    if re.search(r"\b(before\s+launch|pre[\s-]launch|prior\s+to\s+launch|before\s+sep\s*28|before\s+28\s*sep|before\s+28\s+september|w1\s*[-–to]+\s*w?8|weeks?\s*1\s*[-–to]+\s*8)\b", norm):
        periods.append("pre_launch")
    if re.search(r"\b(since\s+launch|after\s+launch|post[\s-]launch|on\s+or\s+after\s+28\s+sep|w9\s*[-–to]+\s*w?16|weeks?\s*9\s*[-–to]+\s*16)\b", norm):
        periods.append("post_launch")
    if re.search(r"\b(all\s+16\s+weeks|16\s+weeks)\b", norm):
        periods.append("all_16_weeks")
    if re.search(r"\b(next\s+4\s+weeks|4\s*week|4-week|four\s+weeks|w17\s*[-–to]+\s*w?20|weeks?\s*17\s*[-–to]+\s*20)\b", norm):
        periods.append("forecast_w17_w20")

    # Specific single week (ignore "16 weeks" / "4 weeks" / "W9-W16" / "W17-W20" ranges already captured)
    for m in re.finditer(r"\b(?:week|wk|w)\s*(\d{1,2})\b", norm):
        wk_num = int(m.group(1))
        if 1 <= wk_num <= 20:
            # Skip if this is part of W9-16 / W1-8 / W17-20 range already tagged
            span_ctx = norm[max(0, m.start() - 10):min(len(norm), m.end() + 12)]
            if re.search(r"w\s*(1|9|17)\s*[-–to]+\s*w?\s*(8|16|20)", span_ctx) or re.search(r"weeks?\s*(1|9|17)\s*[-–to]+\s*(8|16|20)", span_ctx):
                continue
            tag = f"week_{wk_num}"
            if tag not in periods:
                periods.append(tag)

    # Specific months (ignore "28 sep" inside launch definition phrases already covered)
    stripped_launch = re.sub(r"(28\s+sep(?:tember)?|sep(?:tember)?\s+28)(\s+2026)?", " ", norm)
    for mm in MONTH_PATTERN.finditer(stripped_launch):
        mtag = f"month_{mm.group(1)}"
        if mtag not in periods:
            periods.append(mtag)

    # Specific calendar dates or relative date phrases
    if re.search(r"\b\d{4}\s+\d{2}\s+\d{2}\b", norm) or re.search(r"\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b", stripped_launch):
        periods.append("specific_date")
    if re.search(r"\b(yesterday|today|last\s+week|this\s+week|last\s+month|weekend|weekends|weekday|weekdays|diwali|festival|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", norm):
        periods.append("specific_date_or_dow")

    filters["period"] = periods

    # 3. Day / Night band
    bands: list[str] = []
    if re.search(r"\b(night|nights|midnight|00\s*00\s*04\s*00|overnight)\b", norm):
        bands.append("night")
    if re.search(r"\b(day|daytime|days)\b", norm):
        bands.append("day")
    filters["band"] = bands

    # 4. Specific clock hour / sub-band
    hours: list[str] = []
    raw_low = text.lower()
    for hm in re.finditer(r"\b(\d{1,2})\s*(am|pm)\b", raw_low):
        hours.append(f"{hm.group(1)}{hm.group(2)}")
    for hm in re.finditer(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", raw_low):
        # Ignore full night band notation 00:00-04:00
        ctx = raw_low[max(0, hm.start() - 6):min(len(raw_low), hm.end() + 8)]
        if "00:00" in ctx and "04:00" in ctx:
            continue
        hours.append(f"{hm.group(1)}:{hm.group(2)}")
    for hm in re.finditer(r"\bhour\s*(\d{1,2})\b", norm):
        hours.append(f"hour_{hm.group(1)}")
    if re.search(r"\b(early\s+morning|morning|afternoon|evening|late\s+evening|lunch|dinner|breakfast)\b", norm):
        hours.append("sub_day_hour_band")
    filters["hour"] = sorted(set(hours))

    # 5. Experiment group
    exps: list[str] = []
    if re.search(r"\b(free[\s_]delivery|treatment|waiver\s+group|waived\s+group)\b", norm) or (
        "free" in tokens and "delivery" in tokens and "group" in tokens
    ):
        exps.append("free_delivery")
    if re.search(r"\b(control|control\s+group|paid\s+group|non[\s-]waiver\s+group)\b", norm):
        exps.append("control")
    filters["exp_group"] = exps

    return filters


@dataclass(frozen=True)
class Intent:
    intent_id: str
    category: str
    title: str
    example_question: str
    keywords: tuple[str, ...]
    phrases: tuple[str, ...]
    definition: str
    sql_query: str
    resolver: Callable[[dict[str, pd.DataFrame]], tuple[str, pd.DataFrame | None]]
    negative_keywords: tuple[str, ...] = ()
    # Strict filter support declaration (anything NOT listed here causes a refusal!)
    allowed_periods: frozenset[str] = frozenset()
    allowed_bands: frozenset[str] = frozenset()
    allows_city_filter: bool = False
    allows_hour_filter: bool = False
    allows_exp_group_filter: bool = False
    requires_both_exp_groups: bool = False


def _get_qa_row(bundle: dict[str, pd.DataFrame], q_num: int) -> pd.Series:
    df = bundle["questions"]
    return df.loc[df["q_num"] == q_num].iloc[0]


def _resolve_qa(q_num: int, detail_fn: Callable[[dict[str, pd.DataFrame]], pd.DataFrame | None] | None = None):
    def _fn(bundle: dict[str, pd.DataFrame]) -> tuple[str, pd.DataFrame | None]:
        r = _get_qa_row(bundle, q_num)
        tbl = detail_fn(bundle) if detail_fn is not None else None
        return str(r["answer"]), tbl
    return _fn


def _resolve_margin_waterfall(bundle: dict[str, pd.DataFrame]) -> tuple[str, pd.DataFrame | None]:
    o = bundle["orders"]
    post = o[o["is_post_launch"]]
    cal = bundle["store_night_calendar"]
    sc_total = float(cal["store_night_cost_inr"].sum())
    rows = []
    for band in ["night", "day"]:
        sub = post[post["day_night_band"] == band]
        n = len(sub)
        gmv = float(sub["gmv"].sum())
        disc = float(sub["discount"].sum())
        gm22 = float((sub["gmv"] - sub["discount"]).sum() * 0.22)
        fee = float(sub["delivery_fee"].sum())
        net_rev = gm22 + fee
        rider = float(sub["rider_cost"].sum())
        pkg = float(sub["packaging_cost"].sum())
        sc = sc_total if band == "night" else 0.0
        cm_pre = float(sub["cm_pre_store_headline"].sum())
        cm_h = cm_pre - sc
        cm22 = float(sub["cm_pre_store_sens_22"].sum()) - sc
        cm100 = float(sub["cm_pre_store_sens_100"].sum()) - sc
        rows.append({
            "band": band,
            "orders": n,
            "gmv_per_ord": round(gmv / n, 2),
            "discount_per_ord": round(disc / n, 2),
            "goods_margin_22_per_ord": round(gm22 / n, 2),
            "delivery_fee_per_ord": round(fee / n, 2),
            "net_rev_per_ord": round(net_rev / n, 2),
            "rider_per_ord": round(rider / n, 2),
            "pkg_per_ord": round(pkg / n, 2),
            "store_cost_per_ord": round(sc / n, 2),
            "cm_pre_store_per_ord": round(cm_pre / n, 2),
            "cm_headline_per_ord": round(cm_h / n, 2),
            "cm_headline_total": round(cm_h, 2),
            "cm_sens22_per_ord": round(cm22 / n, 2),
            "cm_sens100_per_ord": round(cm100 / n, 2),
        })
    df = pd.DataFrame(rows)
    n_row = df[df["band"] == "night"].iloc[0]
    d_row = df[df["band"] == "day"].iloc[0]
    ans = (
        f"Night loses ₹{abs(n_row['cm_headline_total']):,.2f} total (₹{n_row['cm_headline_per_ord']:.2f}/order; "
        f"+₹{n_row['cm_pre_store_per_ord']:.2f}/order before ₹{n_row['store_cost_per_ord']:.2f} store cost). "
        f"Day earns +₹{d_row['cm_headline_total']:,.2f} total (+₹{d_row['cm_headline_per_ord']:.2f}/order)."
    )
    return ans, df


def _resolve_refund_sens(bundle: dict[str, pd.DataFrame]) -> tuple[str, pd.DataFrame | None]:
    _, wf = _resolve_margin_waterfall(bundle)
    assert wf is not None
    sub = wf[["band", "orders", "cm_headline_per_ord", "cm_sens22_per_ord", "cm_sens100_per_ord"]].copy()
    nr = sub[sub["band"] == "night"].iloc[0]
    dr = sub[sub["band"] == "day"].iloc[0]
    ans = (
        f"Night CM/order: ₹{nr['cm_headline_per_ord']:.2f} (0% headline), "
        f"₹{nr['cm_sens22_per_ord']:.2f} (22% refund deduction), "
        f"₹{nr['cm_sens100_per_ord']:.2f} (100% refund deduction). "
        f"Day CM/order: ₹{dr['cm_headline_per_ord']:.2f} / ₹{dr['cm_sens22_per_ord']:.2f} / ₹{dr['cm_sens100_per_ord']:.2f}."
    )
    return ans, sub


def _resolve_no_waiver_cf(bundle: dict[str, pd.DataFrame]) -> tuple[str, pd.DataFrame | None]:
    cf = bundle["counterfactual"]
    all_r = cf[cf["city"] == "ALL CITIES"].iloc[0]
    b_r = cf[cf["city"] == "Bengaluru"].iloc[0]
    m_r = cf[cf["city"] == "Mumbai"].iloc[0]
    ans = (
        f"If all users paid ₹25 like control, night loss drops from ₹{all_r['actual_total_cm']:,.2f} "
        f"to ₹{all_r['cf_total_cm']:,.2f} — saving ₹{all_r['waiver_removal_gain_inr']:,.2f} "
        f"({all_r['pct_of_actual_loss_caused_by_waiver']:.2f}% of actual night loss). "
        f"Bengaluru turns positive (+₹{b_r['cf_total_cm']:,.2f}, +₹{b_r['cf_cm_per_order']:.2f}/order); "
        f"Mumbai sits on the break-even line ({m_r['cf_ord_per_sn']:.2f} vs {m_r['be_ord_per_sn_at_25_fee']:.2f} needed, "
        f"₹{m_r['cf_cm_per_order']:.2f}/order)."
    )
    return ans, cf[[
        "city", "actual_ord_per_sn", "actual_total_cm", "cf_ord_per_sn",
        "be_ord_per_sn_at_25_fee", "cf_total_cm", "cf_cm_per_order", "pct_of_actual_loss_caused_by_waiver"
    ]]


def _resolve_exp_total_cm(bundle: dict[str, pd.DataFrame]) -> tuple[str, pd.DataFrame | None]:
    from decimal import Decimal, ROUND_HALF_UP
    eff = bundle["exp_effects"]
    rob = bundle["exp_robustness"]
    r_tot = eff[eff["column"] == "post_total_var_cm_headline"].iloc[0]
    r_adj = rob[rob["specification"].str.contains("TOTAL margin/user \\(headline\\) — adj \\(pre_cm", regex=True)].iloc[0]
    r_day = eff[eff["column"] == "post_day_var_cm_headline"].iloc[0]
    diff_2dp = Decimal(str(r_tot["abs_diff"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    ans = (
        f"Unadjusted TOTAL (Day+Night) margin/user effect: ₹{diff_2dp} "
        f"(95% CI [₹{r_tot['ci95_low']:.2f}, ₹{r_tot['ci95_high']:.2f}], p = {r_tot['p_value']:.4f}) — "
        f"about ₹{abs(r_tot['abs_diff'] * 21098) / 1e5:.2f} lakh loss on 21,098 treated users. "
        f"Covariate-adjusted (pre_cm, pre_orders, tenure): ₹{r_adj['coef']:.2f}/user (p = {r_adj['p_value']:.4f}, R² = {r_adj['r_squared']:.3f}). "
        f"Daytime spillover alone: +₹{r_day['abs_diff']:.2f}/user (p = {r_day['p_value']:.4f}, not significant)."
    )
    return ans, rob[["specification", "coef", "ci95_low", "ci95_high", "p_value", "r_squared"]]


def _resolve_novelty(bundle: dict[str, pd.DataFrame]) -> tuple[str, pd.DataFrame | None]:
    wk = bundle["exp_weekly"]
    diag = bundle["exp_diagnostics"].iloc[0]
    ans = (
        f"Fee-waiver lift faded significantly over Weeks 9–16 "
        f"(slope = {diag['novelty_interaction_coef']:+.5f} orders/user/week, p = {diag['novelty_interaction_p_value']:.2e}): "
        f"from +{wk.iloc[0]['night_lift_pct']:.1f}% in W9 (and +{wk.iloc[1]['night_lift_pct']:.1f}% in W10; ~+31.9% W9–10 combined) "
        f"to +{wk.iloc[6]['night_lift_pct']:.1f}% in W15 and {wk.iloc[7]['night_lift_pct']:+.2f}% in W16 (~+3.7% W15–16 combined, not significant)."
    )
    return ans, wk[["week_num", "night_opu_ctrl", "night_opu_trt", "night_lift_pct", "p_value", "total_cm_diff_per_user"]]


def _resolve_srm_compliance(bundle: dict[str, pd.DataFrame]) -> tuple[str, pd.DataFrame | None]:
    d = bundle["exp_diagnostics"].iloc[0]
    o = bundle["orders"]
    post_n = o[o["is_post_launch"] & (o["day_night_band"] == "night")]
    trt_zero = 100.0 * (post_n.loc[post_n["experiment_group"] == "free_delivery", "delivery_fee"] == 0).mean()
    ctrl_25 = 100.0 * (post_n.loc[post_n["experiment_group"] == "control", "delivery_fee"] == 25).mean()
    ans = (
        f"Assignment: {int(d['treatment_users']):,} free_delivery ({d['treatment_share_pct']:.2f}%) vs "
        f"{int(d['control_users']):,} control — SRM χ² = {d['srm_chi2']:.4f}, p = {d['srm_p_value']:.4f} (PASS). "
        f"City balance p = {d['city_balance_p_value']:.4f} (PASS). "
        f"Fee-waiver compliance: {trt_zero:.1f}% of free_delivery night orders paid ₹0; {ctrl_25:.1f}% of control night orders paid ₹25."
    )
    return ans, bundle["exp_diagnostics"][[
        "total_assigned_users", "control_users", "treatment_users",
        "srm_chi2", "srm_p_value", "city_balance_chi2", "city_balance_p_value"
    ]]


def _resolve_exp_scope(_: dict[str, pd.DataFrame]) -> tuple[str, pd.DataFrame | None]:
    ans = (
        "This experiment CANNOT tell us whether night delivery itself builds a habit or adds net-new orders vs daytime. "
        "Both free_delivery and control had access to night delivery (00:00–04:00 IST), so the A/B test isolates ONLY the "
        "effect of the ₹25 night delivery fee waiver. Likewise, the 85.72% night repeat rate shows buyers return at night, "
        "not that those orders are incremental over daytime."
    )
    return ans, None


def _resolve_bonus_day_behavior(bundle: dict[str, pd.DataFrame]) -> tuple[str, pd.DataFrame | None]:
    b1 = bundle.get("bonus_day_behavior")
    if b1 is None or len(b1) == 0:
        return "Bonus day-behavior table not loaded in dashboard/data/.", None
    ans = (
        "Matched (CEM) night users vs similar non-night users (same city, experiment group, and pre-launch daytime order count) "
        "show Δ day orders of −0.0148 vs +0.0171 (DiD = −0.0319 orders/user, 95% CI [−0.0874, +0.0236], p = 0.2594; not significant). "
        "WARNING: Night use is self-selected — this is associational, NOT causal."
    )
    return ans, b1


def _resolve_bonus_forecast(bundle: dict[str, pd.DataFrame]) -> tuple[str, pd.DataFrame | None]:
    fc = bundle.get("bonus_night_forecast")
    if fc is None or len(fc) == 0:
        return "Bonus forecast table not loaded in dashboard/data/.", None
    tot = fc.groupby("city", as_index=False).agg(
        no_waiver_4wk=("no_waiver_pred", "sum"),
        with_waiver_4wk=("with_waiver_pred", "sum"),
    )
    tot["no_waiver_ord_per_sn"] = (tot["no_waiver_4wk"] / 112.0).round(2)
    tot["with_waiver_ord_per_sn"] = (tot["with_waiver_4wk"] / 112.0).round(2)
    total_nw = float(tot["no_waiver_4wk"].sum())
    total_w = float(tot["with_waiver_4wk"].sum())
    ans = (
        f"4-week forecast (W17–W20: 23 Nov – 20 Dec 2026, trailing 4-wk mean): "
        f"No-waiver (₹25 fee) ≈ {total_nw:,.0f} orders total; With-waiver central (+1.82% total / +3.67% treated lift) ≈ {total_w:,.0f} orders. "
        f"Mumbai sits on the break-even line (37.30 forecast vs 37.14 BE, 95% PI [33.9, 40.8]); Bengaluru clears BE (42.80); "
        f"Hyderabad (21.68) and Gurugram (21.13) remain far below."
    )
    return ans, tot


def _city_detail(bundle: dict[str, pd.DataFrame]) -> pd.DataFrame:
    o = bundle["orders"]
    post = o[o["is_post_launch"]]
    g = post.groupby("city", as_index=False).agg(
        gross_gmv=("gmv", "sum"), refund_gmv=("refund_gmv", "sum")
    )
    g["net_gmv"] = (g["gross_gmv"] + g["refund_gmv"]).round(2)
    g["gross_gmv"] = g["gross_gmv"].round(2)
    g["refund_gmv"] = g["refund_gmv"].round(2)
    return g.sort_values("net_gmv", ascending=False)


def _q7_detail(bundle: dict[str, pd.DataFrame]) -> pd.DataFrame:
    cf = bundle["counterfactual"]
    return cf[cf["city"] != "ALL CITIES"][["city", "actual_ord_per_sn", "actual_total_cm", "actual_cm_per_order"]].sort_values("actual_cm_per_order")


def _q12_detail(bundle: dict[str, pd.DataFrame]) -> pd.DataFrame:
    eff = bundle["exp_effects"]
    return eff[eff["column"] == "post_night_orders"].head(1)[["metric", "control_mean", "treatment_mean", "abs_diff", "ci95_low", "ci95_high", "lift_pct", "p_value"]]


INTENTS: list[Intent] = [
    # --- The 12 Binding Business Questions ---
    Intent(
        "Q01", "12 Business Questions", "Q1: Total delivered orders (all 16 weeks)",
        "How many delivered orders are there after cleaning?",
        ("delivered", "orders", "total", "cleaning", "cleaned", "count", "16", "weeks", "how many"),
        ("how many delivered orders", "delivered orders after cleaning", "total cleaned orders", "total orders 16 weeks", "order count"),
        "Unique non-test DELIVERED orders across all 16 weeks (W1–W16: 3 Aug – 22 Nov 2026 IST), after deduplicating order_id, converting UTC→IST, and canonicalizing cities.",
        "SELECT COUNT(*) AS delivered_orders FROM clean_delivered_orders;",
        _resolve_qa(1),
        negative_keywords=("duplicate", "utc", "night share", "repeat", "refund", "aov", "margin", "forecast", "experiment", "daytime", "on time"),
        allowed_periods=frozenset({"all_16_weeks"}),
    ),
    Intent(
        "Q02", "12 Business Questions", "Q2: Net GMV by city since launch (ranked)",
        "What is the net GMV by city since launch?",
        ("net", "gmv", "city", "cities", "rank", "ranked", "ranking", "sales", "biggest", "revenue"),
        ("net gmv by city", "gmv by city", "rank the cities", "top city by gmv", "city ranking", "city net gmv"),
        "Sum of GMV minus linked refund GMV (negative rows attributed to original order time/city) for post-launch delivered orders (≥28 Sep 2026 IST).",
        "SELECT city, ROUND(SUM(gmv), 2) AS gross_gmv, ROUND(SUM(refund_gmv), 2) AS refund_gmv, ROUND(SUM(net_gmv), 2) AS net_gmv, RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank FROM clean_delivered_orders WHERE is_post_launch GROUP BY city ORDER BY city_rank;",
        _resolve_qa(2, _city_detail),
        negative_keywords=("margin", "worst", "negative", "forecast"),
        allowed_periods=frozenset({"post_launch"}),
    ),
    Intent(
        "Q03", "12 Business Questions", "Q3: Night share of orders (%)",
        "What share of orders since launch are night orders?",
        ("share", "percent", "percentage", "proportion", "fraction", "night", "orders", "%"),
        ("share of orders", "night share", "what % of orders are night", "percentage of night orders", "how much of orders are night"),
        "Post-launch delivered night orders (00:00–04:00 IST) divided by all post-launch delivered orders (≥28 Sep 2026 IST).",
        "SELECT SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders, COUNT(*) AS total_orders, ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct FROM clean_delivered_orders WHERE is_post_launch;",
        _resolve_qa(3),
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night"}),
    ),
    Intent(
        "Q04", "12 Business Questions", "Q4: Average order value (AOV) — night vs day",
        "What is the AOV of night and day orders?",
        ("aov", "average", "order", "value", "basket", "ticket", "size", "night", "day"),
        ("average order value", "night aov", "day aov", "basket size", "avg order value", "aov"),
        "Mean gross GMV per delivered order since launch (≥28 Sep 2026 IST), split by night (00:00–04:00 IST) vs day (06:00–24:00 IST).",
        "SELECT day_night_band, COUNT(*) AS orders, ROUND(AVG(gmv), 2) AS aov_gmv FROM clean_delivered_orders WHERE is_post_launch GROUP BY day_night_band ORDER BY day_night_band DESC;",
        _resolve_qa(4),
        negative_keywords=("duplicate", "utc", "refund", "repeat", "on time", "on-time"),
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night", "day"}),
    ),
    Intent(
        "Q05", "12 Business Questions", "Q5: On-time delivery % — night vs day",
        "What is the on-time % for night and day orders?",
        ("on-time", "ontime", "sla", "promised", "late", "punctual", "delivery", "time", "minutes"),
        ("on time", "on-time", "delivered within promised", "sla %", "late deliveries", "delivery speed"),
        "Percentage of post-launch delivered orders with delivered_minutes <= promised_minutes, split by night vs day.",
        "SELECT day_night_band, SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders, COUNT(*) AS total_orders, ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct FROM clean_delivered_orders WHERE is_post_launch GROUP BY day_night_band ORDER BY day_night_band DESC;",
        _resolve_qa(5),
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night", "day"}),
    ),
    Intent(
        "Q06", "12 Business Questions", "Q6: Contribution margin per order — night vs day",
        "What is the contribution margin per order for night and day?",
        ("contribution", "margin", "cm", "order", "profit", "loss", "night", "day", "unit"),
        ("contribution margin per order", "margin per order", "cm per order", "cm/order", "profit per order", "loss per order"),
        "Headline formula per cost_sheet.json (0% refund deduction): 22% × (GMV − discount) + delivery fee − rider cost − ₹7 packaging − ₹2,300/store-night fixed cost (896 store-nights). 22% and 100% refund deductions shown as sensitivities.",
        "SELECT day_night_band, orders, cm_headline_per_order, cm_sens_22_per_order, cm_sens_100_per_order FROM ue_waterfall_day_vs_night ORDER BY day_night_band DESC;",
        _resolve_qa(6),
        negative_keywords=("worst city", "which city", "most negative", "waterfall", "breakdown", "experiment", "waiver", "assigned user", "counterfactual"),
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night", "day"}),
    ),
    Intent(
        "Q07", "12 Business Questions", "Q7: City with most negative night CM/order",
        "Which city has the most negative contribution margin per night order?",
        ("worst", "most", "negative", "city", "losing", "bleeding", "lowest", "bad", "night", "margin"),
        ("most negative contribution margin", "worst city", "which city loses the most", "worst performing city", "lowest margin city"),
        "Post-launch night delivered orders ranked by city headline contribution margin per order (including each city's 224 store-nights × ₹2,300 = ₹515,200 fixed cost).",
        "SELECT city, orders, store_nights, orders_per_store_night, cm_headline, cm_headline_per_order FROM ue_by_day_night_city WHERE day_night_band = 'night' ORDER BY cm_headline_per_order ASC;",
        _resolve_qa(7, _q7_detail),
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night"}),
    ),
    Intent(
        "Q08", "12 Business Questions", "Q8: Night repeat rate (%)",
        "What is the night repeat rate?",
        ("repeat", "retention", "returning", "twice", "come", "back", "night", "rate", "customers"),
        ("night repeat rate", "repeat rate", "placed 2 or more", "customers with 2+", "repeat customers at night"),
        "Of unique customers with ≥1 post-launch delivered night order, the % who placed ≥2 post-launch delivered night orders. Note: does NOT prove incrementality over daytime.",
        "WITH cust_night AS (SELECT customer_id, COUNT(*) AS night_orders FROM clean_delivered_orders WHERE is_post_launch AND is_night GROUP BY customer_id) SELECT COUNT(*) AS night_customers, SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers, ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS repeat_rate_pct FROM cust_night;",
        _resolve_qa(8),
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night"}),
    ),
    Intent(
        "Q09", "12 Business Questions", "Q9: Refund rate — night vs day",
        "What is the refund rate for night and day orders?",
        ("refund", "refunded", "refunds", "rate", "return", "gmv", "night", "day"),
        ("refund rate", "refunded gmv", "how many refunds", "percent refunded"),
        "Absolute refunded GMV (linked via base_order_id and attributed to original order's time & band) divided by gross GMV of post-launch delivered orders.",
        "SELECT day_night_band, ROUND(SUM(gmv), 2) AS gross_gmv, ROUND(-SUM(refund_gmv), 2) AS refunded_gmv, ROUND(100.0 * (-SUM(refund_gmv)) / SUM(gmv), 2) AS refund_rate_gmv_pct FROM clean_delivered_orders WHERE is_post_launch GROUP BY day_night_band ORDER BY day_night_band DESC;",
        _resolve_qa(9),
        negative_keywords=("sensitivity", "deduction", "margin impact"),
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night", "day"}),
    ),
    Intent(
        "Q10", "12 Business Questions", "Q10: Duplicate order rows removed",
        "How many duplicate order rows did you remove?",
        ("duplicate", "duplicates", "dedup", "deduplicated", "removed", "rows", "dup"),
        ("duplicate order rows", "duplicates removed", "how many duplicates", "duplicate rows", "duplicate"),
        "All excess duplicate order_id rows removed from raw_orders across all statuses & test flags (3,702 total = 3,461 delivered non-test + 16 delivered test + 101 cancelled non-test + 1 cancelled test + 123 refunded non-test).",
        "SELECT (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM clean_orders_all) AS duplicate_rows_removed;",
        _resolve_qa(10),
    ),
    Intent(
        "Q11", "12 Business Questions", "Q11: Raw rows stamped in UTC",
        "How many raw rows have timestamps stamped in UTC?",
        ("utc", "timestamp", "timestamps", "timezone", "ist", "legacy", "legacy_pos", "raw", "z"),
        ("rows stamped in utc", "utc rows", "timestamps in utc", "raw utc", "how many utc"),
        "Raw rows in orders.csv whose created_at ends with 'Z' (100% match with source_system='legacy_pos'), counted BEFORE any cleaning or deduplication.",
        "SELECT COUNT(*) AS raw_utc_rows FROM raw_orders WHERE ENDS_WITH(created_at, 'Z');",
        _resolve_qa(11),
    ),
    Intent(
        "Q12", "12 Business Questions", "Q12: Experiment night orders per assigned user & lift",
        "How many night orders per assigned user did free delivery vs control place?",
        ("experiment", "assigned", "user", "lift", "free_delivery", "free", "delivery", "control", "night", "orders"),
        ("night orders per assigned user", "orders per assigned user", "q12", "lift of free delivery", "free delivery vs control night orders", "experiment lift"),
        "Intention-to-Treat (ITT) across ALL 42,000 assigned users (including zero-order users): 21,098 free_delivery vs 20,902 control, post-launch delivered night orders (W9–W16).",
        "WITH user_night AS (SELECT e.customer_id, e.experiment_group, COUNT(d.order_id) AS night_orders FROM raw_experiment_assignment e LEFT JOIN clean_delivered_orders d ON e.customer_id = d.customer_id AND d.is_post_launch AND d.is_night GROUP BY e.customer_id, e.experiment_group) SELECT experiment_group, COUNT(*) AS assigned_users, SUM(night_orders) AS total_night_orders, ROUND(AVG(night_orders), 4) AS night_orders_per_user FROM user_night GROUP BY experiment_group;",
        _resolve_qa(12, _q12_detail),
        negative_keywords=("novelty", "weekly", "fade", "week 16", "srm", "balance", "compliance", "total margin", "day and night", "day+night"),
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night"}),
        allows_exp_group_filter=True,
    ),
    # --- Margin / Unit Economics ---
    Intent(
        "M_WATERFALL", "Unit Economics", "Day vs Night P&L Waterfall",
        "Show the unit economics waterfall for night vs day.",
        ("waterfall", "pnl", "p&l", "bridge", "breakdown", "economics", "rider", "packaging", "store", "cost"),
        ("unit economics waterfall", "night vs day waterfall", "pnl breakdown", "margin waterfall", "cost breakdown", "how much does night lose"),
        "Full post-launch P&L bridge from GMV → discount → 22% goods margin → delivery fee → net revenue → rider cost → ₹7 packaging → ₹2,300/store-night fixed cost → contribution margin.",
        "SELECT * FROM ue_waterfall_day_vs_night;",
        _resolve_margin_waterfall,
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night", "day"}),
    ),
    Intent(
        "M_REFUND_SENS", "Unit Economics", "Refund deduction sensitivity (0%, 22%, 100%)",
        "How do refunds affect contribution margin (0%, 22%, 100%)?",
        ("refund", "sensitivity", "deduction", "0%", "22%", "100%", "salvage", "margin"),
        ("refund sensitivity", "refunds affect contribution margin", "22% refund", "100% refund", "with refund deduction"),
        "Compares headline (0% refund deduction, literal cost_sheet.json) vs 22% (margin lost on refunded goods) vs 100% (full refunded cash lost).",
        "SELECT day_night_band, cm_headline_per_order, cm_sens_22_per_order, cm_sens_100_per_order FROM ue_waterfall_day_vs_night;",
        _resolve_refund_sens,
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night", "day"}),
    ),
    Intent(
        "M_NO_WAIVER_CF", "Unit Economics", "No-waiver counterfactual (all pay ₹25)",
        "What happens to night margin if we end the free-delivery waiver?",
        ("waiver", "end", "remove", "without", "counterfactual", "break-even", "breakeven", "25", "scenario", "saving"),
        ("remove the waiver", "end the waiver", "without free delivery", "no waiver counterfactual", "if everyone pays 25", "break even", "breakeven", "what if we charge 25"),
        "Counterfactual scaling each city's control night orders to all assigned users at ₹25 fee with unchanged ₹20.61L fixed store cost. Model estimate — ignores daytime spillover (see Experiment total margin for the cautious ₹1.57L figure).",
        "SELECT * FROM ue_night_counterfactual_no_waiver;",
        _resolve_no_waiver_cf,
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night"}),
        allows_exp_group_filter=True,
    ),
    # --- Experiment ---
    Intent(
        "E_TOTAL_CM", "Experiment (M4)", "Waiver effect on TOTAL (Day+Night) margin per user",
        "What is the fee waiver's effect on total margin per user?",
        ("total", "margin", "user", "day", "night", "day+night", "waiver", "effect", "robustness", "adjusted", "cannibalization", "spillover", "1.57"),
        ("total margin per user", "day and night margin", "day+night margin", "does the waiver lose money", "covariate adjusted", "cannibalization"),
        "ITT Welch t-test across all 42,000 assigned users (plus HC3 OLS adjusting for pre-launch margin, orders, and tenure). Fixed store cost is identical across arms.",
        "SELECT * FROM exp_treatment_effects WHERE column = 'post_total_var_cm_headline' AND NOT ENDS_WITH(metric, '*');",
        _resolve_exp_total_cm,
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night", "day"}),
        allows_exp_group_filter=True,
    ),
    Intent(
        "E_NOVELTY", "Experiment (M4)", "Weekly novelty-effect check (W9–W16)",
        "Is the free-delivery lift a novelty effect that fades over time?",
        ("novelty", "fade", "fading", "decay", "week", "weekly", "trend", "over", "time", "w16", "w15", "w9"),
        ("novelty effect", "weekly lift", "does the lift fade", "lift over time", "week by week", "week 16"),
        "Weekly ITT night orders/user lift (W9–W16) and linear interaction regression (is_treatment × wk_idx) with user-clustered standard errors across all 42,000 users.",
        "SELECT * FROM exp_weekly_effects ORDER BY week_num;",
        _resolve_novelty,
        allowed_periods=frozenset({"post_launch", "week_9", "week_10", "week_11", "week_12", "week_13", "week_14", "week_15", "week_16"}),
        allowed_bands=frozenset({"night"}),
        allows_exp_group_filter=True,
    ),
    Intent(
        "E_COMPLIANCE_SRM", "Experiment (M4)", "Randomisation (SRM), balance & fee compliance",
        "Was the experiment randomised properly and was the fee waiver applied?",
        ("srm", "randomisation", "randomization", "random", "balance", "compliance", "split", "waiver", "applied", "check", "bias"),
        ("srm check", "randomisation check", "randomization check", "was the fee waiver applied", "balance check", "50/50 split"),
        "Chi-square SRM test vs 50/50 split, city balance test, and % of orders charged ₹0 (free_delivery night) vs ₹25 (control night) vs ₹15 (all day).",
        "SELECT * FROM exp_diagnostics; SELECT * FROM exp_compliance;",
        _resolve_srm_compliance,
        allowed_periods=frozenset({"pre_launch", "post_launch"}),
        allowed_bands=frozenset({"night", "day"}),
        allows_exp_group_filter=True,
    ),
    Intent(
        "E_SCOPE", "Experiment (M4)", "What the experiment CANNOT tell us (habit claim)",
        "Does the experiment prove night delivery itself builds a habit?",
        ("habit", "prove", "cannot", "limitation", "scope", "night", "delivery", "itself", "incremental", "cause", "causal"),
        ("does night delivery build a habit", "did night delivery cause", "experiment prove habit", "what can the experiment not tell", "limitation of the experiment"),
        "Scope check on experimental design: both arms had night delivery access; only the ₹25 delivery fee was randomised.",
        "-- Design fact: raw_experiment_assignment applies to night delivery_fee only (both arms had night access).",
        _resolve_exp_scope,
        allowed_periods=frozenset({"post_launch"}),
        allowed_bands=frozenset({"night", "day"}),
        allows_exp_group_filter=True,
    ),
    # --- Bonus ---
    Intent(
        "B_DAY_BEHAVIOR", "Bonus Analyses", "Do night users order more in the day? (Non-causal)",
        "Do night users order more in the daytime after launch?",
        ("daytime", "day", "night", "users", "more", "before", "after", "cem", "matched", "similar", "non-night"),
        ("night users order more in the day", "day ordering behaviour", "day ordering behavior", "daytime orders of night users", "night vs non-night"),
        "Exact CEM-matched difference-in-differences on city × experiment_group × pre_orders_bin (100% of 8,968 night users matched to 33,026 non-night users). Self-selected — associational ONLY, NOT causal.",
        "SELECT * FROM bonus_day_behavior; -- computed read-only by src/bonus_analysis.py",
        _resolve_bonus_day_behavior,
        negative_keywords=("total margin", "experiment effect", "waiver", "cannibalization"),
        allowed_periods=frozenset({"pre_launch", "post_launch"}),
        allowed_bands=frozenset({"night", "day"}),
        allows_exp_group_filter=True,
    ),
    Intent(
        "B_FORECAST", "Bonus Analyses", "4-week night demand forecast by city (W17–W20)",
        "What is the 4-week night demand forecast by city?",
        ("forecast", "predict", "prediction", "projection", "next", "4", "four", "weeks", "w17", "w20", "december", "november", "demand"),
        ("4 week forecast", "4-week forecast", "night demand forecast", "demand forecast", "forecast by city", "next 4 weeks"),
        "Simple trailing 4-week mean (W13–W16) starting where data ends (23 Nov 2026 → 20 Dec 2026), with wide small-sample t(df=3) 95% PIs. Separate lift scenario range: 0% to W13–14 mid lift. Backtest holdout had only 8 points (weak evidence).",
        "SELECT * FROM bonus_night_forecast; -- computed read-only by src/bonus_analysis.py",
        _resolve_bonus_forecast,
        allowed_periods=frozenset({"forecast_w17_w20", "week_17", "week_18", "week_19", "week_20", "month_november", "month_nov", "month_december", "month_dec"}),
        allowed_bands=frozenset({"night"}),
        allows_exp_group_filter=True,
    ),
]


def match_question(query: str) -> tuple[Intent | None, float]:
    """Match a typed question deterministically to one verified Intent or None."""
    norm = _normalize(query)
    if not norm or len(norm) < 3:
        return None, 0.0

    # Immediate guardrail refusal for out-of-scope domains
    for pat in OUT_OF_SCOPE_PATTERNS:
        if re.search(pat, norm):
            return None, 0.0

    tokens = set(norm.split())
    best_intent: Intent | None = None
    best_score = 0.0

    for intent in INTENTS:
        # Penalize explicit negative keywords
        neg_hits = sum(1 for nk in intent.negative_keywords if nk in norm)
        # Strong weight for exact phrase matches
        phrase_score = sum(3.5 for ph in intent.phrases if _normalize(ph) in norm)
        # Keyword token matches
        kw_hits = 0
        for kw in intent.keywords:
            nkw = _normalize(kw)
            if " " in nkw:
                if nkw in norm:
                    kw_hits += 1
            elif nkw in tokens:
                kw_hits += 1
        kw_score = kw_hits * 1.1
        # Exact Q-number shortcut ("q1", "q12", "question 6")
        q_bonus = 0.0
        if intent.intent_id.startswith("Q"):
            qn = int(intent.intent_id[1:])
            if re.search(rf"\b(q0?{qn}|question\s+{qn})\b", norm):
                q_bonus = 6.0

        score = phrase_score + kw_score + q_bonus - neg_hits * 2.5
        if score > best_score:
            best_score = score
            best_intent = intent

    # Strict threshold: refuse weak guesses
    if best_intent is None or best_score < 2.2:
        return None, round(best_score, 2)
    return best_intent, round(best_score, 2)


def unsupported_filters_for_intent(intent: Intent, req: dict[str, list[str]]) -> list[str]:
    """Return human-readable list of requested filters the matched Intent CANNOT apply."""
    unsupported: list[str] = []

    if req["city"] and not intent.allows_city_filter:
        unsupported.append(f"city ({', '.join(req['city'])})")

    bad_periods = [p for p in req["period"] if p not in intent.allowed_periods]
    if bad_periods:
        unsupported.append(f"time period ({', '.join(bad_periods)})")

    bad_bands = [b for b in req["band"] if b not in intent.allowed_bands]
    if bad_bands:
        unsupported.append(f"day/night band ({', '.join(bad_bands)})")

    if req["hour"] and not intent.allows_hour_filter:
        unsupported.append(f"hour ({', '.join(req['hour'])})")

    if req["exp_group"] and not intent.allows_exp_group_filter:
        unsupported.append(f"experiment group ({', '.join(req['exp_group'])})")

    return unsupported


def ask_data(query: str, bundle: dict[str, pd.DataFrame]) -> dict[str, Any]:
    """Run a user question through the deterministic catalog and return a structured result.

    Strict guardrail: if the question contains ANY filter (city, time period, day/night,
    hour, or experiment group) that the matched query does NOT apply, REFUSE and explain
    which filter(s) cannot be applied. Never silently return a broader answer.
    """
    intent, score = match_question(query)
    if intent is None:
        return {
            "matched": False,
            "intent_id": None,
            "category": None,
            "title": "Question not in verified query set",
            "answer": (
                "I could not match your question to a verified, tested query — I never guess. "
                "Try one of the example questions below."
            ),
            "sql_query": None,
            "definition": None,
            "table": None,
            "score": score,
            "unsupported_filters": [],
            "examples": get_example_questions(),
        }

    req_filters = detect_requested_filters(query)
    unsupported = unsupported_filters_for_intent(intent, req_filters)
    if unsupported:
        filt_str = "; ".join(unsupported)
        return {
            "matched": False,
            "intent_id": intent.intent_id,
            "category": intent.category,
            "title": f"Cannot apply filter(s) to {intent.intent_id}",
            "answer": (
                f"I refuse to return a broader answer that ignores your filters. "
                f"The closest verified query ({intent.intent_id}: {intent.title}) cannot apply: {filt_str}. "
                f"Use the sidebar filters on the Overview / Drill-Down tabs for sliced views, or ask the unfiltered question below."
            ),
            "sql_query": None,
            "definition": intent.definition,
            "table": None,
            "score": score,
            "unsupported_filters": unsupported,
            "examples": [(intent.category, intent.example_question)],
        }

    answer, table = intent.resolver(bundle)
    return {
        "matched": True,
        "intent_id": intent.intent_id,
        "category": intent.category,
        "title": intent.title,
        "answer": answer,
        "sql_query": intent.sql_query,
        "definition": intent.definition,
        "table": table,
        "score": score,
        "unsupported_filters": [],
        "examples": [],
    }


def get_example_questions() -> list[tuple[str, str]]:
    """Returns (category, example_question) pairs for UI help & fallback."""
    return [(it.category, it.example_question) for it in INTENTS]
