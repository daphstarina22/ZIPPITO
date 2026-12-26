"""Phase 3 (M4): Rigorous Experiment Analysis for Zippto Night Owl.

Reads DuckDB tables created by sql/04_experiment.sql, runs scipy/statsmodels
tests (SRM, pre-launch balance, Welch t-tests with 95% CIs on all 42,000
assigned users, conditional AOV/frequency checks, city heterogeneity, and
weekly novelty-effect regression with user-clustered SEs), writes summary
tables back to DuckDB (`exp_balance_tests`, `exp_treatment_effects`,
`exp_weekly_effects`, `exp_city_effects`), and writes reports/experiment_report.md.
"""

from __future__ import annotations

from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.formula.api as smf

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "zippto.duckdb"
REPORTS_DIR = ROOT / "reports"


def welch_diff_test(
    df: pd.DataFrame, col: str, label: str, unit: str = "", note: str = ""
) -> dict:
    t_vals = df.loc[df["is_treatment"] == 1, col].astype(float).to_numpy()
    c_vals = df.loc[df["is_treatment"] == 0, col].astype(float).to_numpy()
    n_t, n_c = len(t_vals), len(c_vals)
    m_t, m_c = float(np.mean(t_vals)), float(np.mean(c_vals))
    v_t, v_c = float(np.var(t_vals, ddof=1)), float(np.var(c_vals, ddof=1))
    diff = m_t - m_c
    se = float(np.sqrt(v_t / n_t + v_c / n_c))
    # Welch-Satterthwaite df
    denom = (v_t / n_t) ** 2 / (n_t - 1) + (v_c / n_c) ** 2 / (n_c - 1)
    dof = float((v_t / n_t + v_c / n_c) ** 2 / denom) if denom > 0 else float(n_t + n_c - 2)
    t_crit = float(stats.t.ppf(0.975, dof))
    ci_low, ci_high = diff - t_crit * se, diff + t_crit * se
    t_stat, p_val = stats.ttest_ind(t_vals, c_vals, equal_var=False)
    lift_pct = (diff / abs(m_c) * 100.0) if m_c != 0 else np.nan
    return {
        "metric": label,
        "column": col,
        "n_control": n_c,
        "n_treatment": n_t,
        "control_mean": round(m_c, 4),
        "treatment_mean": round(m_t, 4),
        "abs_diff": round(diff, 4),
        "ci95_low": round(ci_low, 4),
        "ci95_high": round(ci_high, 4),
        "lift_pct": round(float(lift_pct), 2) if np.isfinite(lift_pct) else np.nan,
        "t_stat": round(float(t_stat), 4),
        "p_value": float(p_val),
        "unit": unit,
        "significant_5pct": bool(p_val < 0.05),
        "note": note,
    }


def fmt_p(p: float) -> str:
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.4f}"


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    header = "| " + " | ".join(cols) + " |"
    sep = "| " + " | ".join(["---"] * len(cols)) + " |"
    rows = []
    for _, r in df.iterrows():
        vals = []
        for c in cols:
            v = r[c]
            if pd.isna(v):
                vals.append("—")
            elif isinstance(v, (bool, np.bool_)):
                vals.append("True" if v else "False")
            elif c == "p_value":
                vals.append(fmt_p(float(v)))
            elif isinstance(v, (int, np.integer)):
                vals.append(f"{int(v):,}")
            elif isinstance(v, (float, np.floating)):
                vals.append(f"{float(v):,.4f}" if abs(float(v)) < 10 and not float(v).is_integer() else f"{float(v):,.2f}")
            else:
                vals.append(str(v).replace("|", "\\|"))
        rows.append("| " + " | ".join(vals) + " |")
    return "\n".join([header, sep, *rows])


def run_experiment_analysis(write_db: bool = True) -> None:
    con = duckdb.connect(str(DB_PATH), read_only=not write_db)
    try:
        users = con.execute("SELECT * FROM exp_user_metrics").df()
        compliance = con.execute("SELECT * FROM exp_compliance").df()
        weekly = con.execute("SELECT * FROM exp_user_weekly").df()
        cf = con.execute("SELECT * FROM ue_night_counterfactual_no_waiver").df()
        # Order-level AOV (conditional on orders — clearly labeled non-causal)
        order_night = con.execute("""
            SELECT experiment_group, (experiment_group = 'free_delivery')::INTEGER AS is_treatment,
                   gmv, net_gmv, discount, delivery_fee, cm_pre_store_headline, is_on_time::INTEGER AS is_on_time
            FROM fact_orders
            WHERE is_post_launch AND is_night
        """).df()
        order_day = con.execute("""
            SELECT experiment_group, (experiment_group = 'free_delivery')::INTEGER AS is_treatment,
                   gmv, cm_pre_store_headline
            FROM fact_orders
            WHERE is_post_launch AND NOT is_night
        """).df()
        order_pre = con.execute("""
            SELECT experiment_group, (experiment_group = 'free_delivery')::INTEGER AS is_treatment,
                   gmv, has_refund::INTEGER AS has_refund, is_on_time::INTEGER AS is_on_time
            FROM fact_orders
            WHERE NOT is_post_launch
        """).df()

        # ------------------------------------------------------------------
        # 1. Sample Ratio Mismatch (SRM) & Assignment Checks
        # ------------------------------------------------------------------
        n_total = len(users)
        n_ctrl = int((users["is_treatment"] == 0).sum())
        n_trt = int((users["is_treatment"] == 1).sum())
        srm_chi2, srm_p = stats.chisquare([n_ctrl, n_trt], f_exp=[n_total / 2, n_total / 2])

        city_ct = pd.crosstab(users["city"], users["experiment_group"])
        city_chi2, city_p, city_dof, _ = stats.chi2_contingency(city_ct)

        # ------------------------------------------------------------------
        # 2. Pre-Launch Balance Checks (Weeks 1-8, ALL 42,000 assigned users)
        # ------------------------------------------------------------------
        balance_rows = [
            welch_diff_test(users, "tenure_days_at_launch", "Tenure at launch (days)", "days", "All assigned users"),
            welch_diff_test(users, "pre_converted", "Pre-launch conversion rate (W1-W8)", "prop", "All assigned users"),
            welch_diff_test(users, "pre_orders", "Pre-launch orders / user (W1-W8)", "orders", "All assigned users"),
            welch_diff_test(users, "pre_gmv", "Pre-launch GMV / user (W1-W8)", "INR", "All assigned users"),
            welch_diff_test(users, "pre_cm_headline", "Pre-launch CM / user (W1-W8)", "INR", "All assigned users"),
            welch_diff_test(users, "pre_refund_orders", "Pre-launch refund orders / user", "orders", "All assigned users"),
            welch_diff_test(order_pre, "gmv", "Pre-launch order AOV (order-level)", "INR", "All pre-launch orders"),
            welch_diff_test(order_pre, "has_refund", "Pre-launch order refund rate", "prop", "All pre-launch orders"),
            welch_diff_test(order_pre, "is_on_time", "Pre-launch order on-time rate", "prop", "All pre-launch orders"),
        ]
        balance_df = pd.DataFrame(balance_rows)

        # ------------------------------------------------------------------
        # 3. Treatment Effects — Post-Launch (Weeks 9-16)
        #    ITT on ALL 42,000 assigned users (including zero-order users!)
        # ------------------------------------------------------------------
        buyers_night = users[users["post_night_orders"] > 0].copy()
        buyers_total = users[users["post_total_orders"] > 0].copy()

        effects_rows = [
            # Night ITT (all 42,000 users)
            welch_diff_test(users, "post_night_converted", "Night conversion (0->1+ orders)", "prop", "ITT: all 42,000 users"),
            welch_diff_test(users, "post_night_orders", "Night orders / assigned user (Q12)", "orders", "ITT: all 42,000 users"),
            welch_diff_test(users, "post_night_gmv", "Night GMV / assigned user", "INR", "ITT: all 42,000 users"),
            welch_diff_test(users, "post_night_var_cm_headline", "Night margin / user (headline, pre-fixed)", "INR", "ITT: fixed store cost invariant across arms"),
            welch_diff_test(users, "post_night_full_cm_headline", "Night full CM / user (incl. equal store share)", "INR", "ITT: same diff as var CM by construction"),
            welch_diff_test(users, "post_night_var_cm_sens_22", "Night margin / user (sens 22% refund)", "INR", "ITT: all 42,000 users"),
            welch_diff_test(users, "post_night_var_cm_sens_100", "Night margin / user (sens 100% refund)", "INR", "ITT: all 42,000 users"),
            # Day ITT (cannibalization / spillover check!)
            welch_diff_test(users, "post_day_converted", "Day conversion (0->1+ orders)", "prop", "Spillover/cannibalization check"),
            welch_diff_test(users, "post_day_orders", "Day orders / assigned user", "orders", "Spillover/cannibalization check"),
            welch_diff_test(users, "post_day_gmv", "Day GMV / assigned user", "INR", "Spillover/cannibalization check"),
            welch_diff_test(users, "post_day_var_cm_headline", "Day margin / user (headline)", "INR", "Spillover/cannibalization check"),
            # TOTAL (Day + Night) ITT — headline economic test of the waiver!
            welch_diff_test(users, "post_total_converted", "TOTAL (Day+Night) conversion", "prop", "ITT: all 42,000 users"),
            welch_diff_test(users, "post_total_orders", "TOTAL (Day+Night) orders / user", "orders", "ITT: all 42,000 users"),
            welch_diff_test(users, "post_total_gmv", "TOTAL (Day+Night) GMV / user", "INR", "ITT: all 42,000 users"),
            welch_diff_test(users, "post_total_var_cm_headline", "TOTAL (Day+Night) margin / user (headline)", "INR", "ITT: primary economic effect of waiver"),
            welch_diff_test(users, "post_total_full_cm_headline", "TOTAL (Day+Night) full CM / user (incl. store)", "INR", "ITT: same diff as var CM by construction"),
            welch_diff_test(users, "post_total_var_cm_sens_22", "TOTAL (Day+Night) margin / user (sens 22%)", "INR", "ITT: all 42,000 users"),
            welch_diff_test(users, "post_total_var_cm_sens_100", "TOTAL (Day+Night) margin / user (sens 100%)", "INR", "ITT: all 42,000 users"),
            # Conditional / non-causal diagnostics (buyers & orders only)
            welch_diff_test(buyers_night, "post_night_orders", "Night frequency (orders / night buyer)*", "orders", "*Conditional on buying >=1 night order"),
            welch_diff_test(order_night, "gmv", "Night AOV (GMV / night order)*", "INR", "*Conditional on order placed"),
            welch_diff_test(order_night, "cm_pre_store_headline", "Night var CM / order*", "INR", "*Conditional on order placed"),
            welch_diff_test(order_day, "gmv", "Day AOV (GMV / day order)*", "INR", "*Conditional on order placed"),
            welch_diff_test(buyers_total, "post_total_orders", "TOTAL frequency (orders / active buyer)*", "orders", "*Conditional on buying >=1 order"),
        ]
        effects_df = pd.DataFrame(effects_rows)

        # Total rupee impact of the waiver on the 21,098 treatment users (and extrapolated to all 42,000)
        tot_cm_diff = float(effects_df.loc[effects_df["column"] == "post_total_var_cm_headline", "abs_diff"].iloc[0])
        tot_cm_lo = float(effects_df.loc[effects_df["column"] == "post_total_var_cm_headline", "ci95_low"].iloc[0])
        tot_cm_hi = float(effects_df.loc[effects_df["column"] == "post_total_var_cm_headline", "ci95_high"].iloc[0])
        night_cm_diff = float(effects_df.loc[effects_df["column"] == "post_night_var_cm_headline", "abs_diff"].iloc[0])
        night_cm_lo = float(effects_df.loc[effects_df["column"] == "post_night_var_cm_headline", "ci95_low"].iloc[0])
        night_cm_hi = float(effects_df.loc[effects_df["column"] == "post_night_var_cm_headline", "ci95_high"].iloc[0])

        # ------------------------------------------------------------------
        # 4. City Heterogeneity (ITT on all assigned users within each city)
        # ------------------------------------------------------------------
        city_rows = []
        for city, g in users.groupby("city"):
            rn = welch_diff_test(g, "post_night_orders", "night_orders")
            rd = welch_diff_test(g, "post_day_orders", "day_orders")
            rcm_n = welch_diff_test(g, "post_night_var_cm_headline", "night_var_cm")
            rcm_t = welch_diff_test(g, "post_total_var_cm_headline", "total_var_cm")
            city_rows.append({
                "city": city,
                "assigned_users": len(g),
                "night_opu_ctrl": rn["control_mean"],
                "night_opu_trt": rn["treatment_mean"],
                "night_lift_pct": rn["lift_pct"],
                "night_opu_p": rn["p_value"],
                "day_opu_diff": rd["abs_diff"],
                "day_opu_p": rd["p_value"],
                "night_cm_user_diff": rcm_n["abs_diff"],
                "night_cm_user_ci95": f"[{rcm_n['ci95_low']:.2f}, {rcm_n['ci95_high']:.2f}]",
                "total_cm_user_diff": rcm_t["abs_diff"],
                "total_cm_user_ci95": f"[{rcm_t['ci95_low']:.2f}, {rcm_t['ci95_high']:.2f}]",
                "total_cm_user_p": rcm_t["p_value"],
            })
        city_df = pd.DataFrame(city_rows).sort_values("total_cm_user_diff", ascending=False)

        # ------------------------------------------------------------------
        # 5. Weekly Novelty-Effect Check (Weeks 9-16)
        # ------------------------------------------------------------------
        wk_rows = []
        for wk in range(9, 17):
            sub = weekly[weekly["week_num"] == wk]
            rn = welch_diff_test(sub, "night_orders", "night_orders")
            rc = welch_diff_test(sub, "night_converted", "night_conv")
            rd = welch_diff_test(sub, "day_orders", "day_orders")
            rm = welch_diff_test(sub, "total_var_cm_headline", "total_cm")
            wk_rows.append({
                "week_num": wk,
                "night_opu_ctrl": rn["control_mean"],
                "night_opu_trt": rn["treatment_mean"],
                "night_opu_diff": rn["abs_diff"],
                "ci95_low": rn["ci95_low"],
                "ci95_high": rn["ci95_high"],
                "night_lift_pct": rn["lift_pct"],
                "p_value": rn["p_value"],
                "night_conv_ctrl_pct": round(rc["control_mean"] * 100, 2),
                "night_conv_trt_pct": round(rc["treatment_mean"] * 100, 2),
                "day_opu_diff": rd["abs_diff"],
                "total_cm_diff_per_user": rm["abs_diff"],
                "total_cm_p": rm["p_value"],
            })
        weekly_df = pd.DataFrame(wk_rows)

        # Linear novelty regression: night_orders ~ is_treatment * week_centered (clustered by customer_id)
        weekly["wk_idx"] = weekly["week_num"] - 9
        reg = smf.ols("night_orders ~ is_treatment * wk_idx", data=weekly).fit(
            cov_type="cluster", cov_kwds={"groups": weekly["customer_id"]}
        )
        reg_conv = smf.ols("night_converted ~ is_treatment * wk_idx", data=weekly).fit(
            cov_type="cluster", cov_kwds={"groups": weekly["customer_id"]}
        )
        reg_cm = smf.ols("total_var_cm_headline ~ is_treatment * wk_idx", data=weekly).fit(
            cov_type="cluster", cov_kwds={"groups": weekly["customer_id"]}
        )

        interaction_coef = float(reg.params["is_treatment:wk_idx"])
        interaction_p = float(reg.pvalues["is_treatment:wk_idx"])
        interaction_ci = reg.conf_int().loc["is_treatment:wk_idx"]
        conv_int_coef = float(reg_conv.params["is_treatment:wk_idx"])
        conv_int_p = float(reg_conv.pvalues["is_treatment:wk_idx"])
        cm_int_coef = float(reg_cm.params["is_treatment:wk_idx"])
        cm_int_p = float(reg_cm.pvalues["is_treatment:wk_idx"])

        # Also check W9-W10 vs W15-W16 lift
        early_wks = weekly[weekly["week_num"].isin([9, 10])].groupby(["customer_id", "is_treatment"], as_index=False)["night_orders"].sum()
        late_wks = weekly[weekly["week_num"].isin([15, 16])].groupby(["customer_id", "is_treatment"], as_index=False)["night_orders"].sum()
        early_t = welch_diff_test(early_wks, "night_orders", "early")
        late_t = welch_diff_test(late_wks, "night_orders", "late")

        # Covariate-adjusted robustness checks (OLS with HC3 robust SEs)
        rob_models = [
            ("Night orders/user — unadjusted (Welch)", "post_night_orders ~ is_treatment"),
            ("Night orders/user — adj (pre_cm, pre_orders, tenure)", "post_night_orders ~ is_treatment + pre_cm_headline + pre_orders + tenure_days_at_launch"),
            ("Night orders/user — adj (+ city, pre_converted)", "post_night_orders ~ is_treatment + pre_cm_headline + pre_orders + tenure_days_at_launch + pre_converted + C(city)"),
            ("TOTAL margin/user (headline) — unadjusted (Welch)", "post_total_var_cm_headline ~ is_treatment"),
            ("TOTAL margin/user (headline) — adj (pre_cm, pre_orders, tenure)", "post_total_var_cm_headline ~ is_treatment + pre_cm_headline + pre_orders + tenure_days_at_launch"),
            ("TOTAL margin/user (headline) — adj (+ city, pre_converted)", "post_total_var_cm_headline ~ is_treatment + pre_cm_headline + pre_orders + tenure_days_at_launch + pre_converted + C(city)"),
            ("TOTAL margin/user (sens 22%) — adj (pre_cm, pre_orders, tenure)", "post_total_var_cm_sens_22 ~ is_treatment + pre_cm_headline + pre_orders + tenure_days_at_launch"),
            ("TOTAL margin/user (sens 100%) — adj (pre_cm, pre_orders, tenure)", "post_total_var_cm_sens_100 ~ is_treatment + pre_cm_headline + pre_orders + tenure_days_at_launch"),
        ]
        rob_rows = []
        for label, formula in rob_models:
            m = smf.ols(formula, data=users).fit(cov_type="HC3")
            coef = float(m.params["is_treatment"])
            se = float(m.bse["is_treatment"])
            ci = m.conf_int().loc["is_treatment"]
            pval = float(m.pvalues["is_treatment"])
            rob_rows.append({
                "specification": label,
                "formula": formula,
                "coef": round(coef, 4),
                "se_hc3": round(se, 4),
                "ci95_low": round(float(ci[0]), 4),
                "ci95_high": round(float(ci[1]), 4),
                "p_value": pval,
                "r_squared": round(float(m.rsquared), 4),
            })
        rob_df = pd.DataFrame(rob_rows)

        # Write tables back to DuckDB for dashboard / memo queries
        if write_db:
            con.register("tmp_balance", balance_df)
            con.execute("CREATE OR REPLACE TABLE exp_balance_tests AS SELECT * FROM tmp_balance")
            con.register("tmp_effects", effects_df)
            con.execute("CREATE OR REPLACE TABLE exp_treatment_effects AS SELECT * FROM tmp_effects")
            con.register("tmp_weekly", weekly_df)
            con.execute("CREATE OR REPLACE TABLE exp_weekly_effects AS SELECT * FROM tmp_weekly")
            con.register("tmp_city", city_df)
            con.execute("CREATE OR REPLACE TABLE exp_city_effects AS SELECT * FROM tmp_city")
            con.register("tmp_rob", rob_df)
            con.execute("CREATE OR REPLACE TABLE exp_robustness_checks AS SELECT * FROM tmp_rob")

            srm_summary = pd.DataFrame([{
                "total_assigned_users": n_total,
                "control_users": n_ctrl,
                "treatment_users": n_trt,
                "treatment_share_pct": round(100.0 * n_trt / n_total, 2),
                "srm_chi2": round(float(srm_chi2), 4),
                "srm_p_value": float(srm_p),
                "city_balance_chi2": round(float(city_chi2), 4),
                "city_balance_p_value": float(city_p),
                "novelty_interaction_coef": round(interaction_coef, 5),
                "novelty_interaction_ci_low": round(float(interaction_ci[0]), 5),
                "novelty_interaction_ci_high": round(float(interaction_ci[1]), 5),
                "novelty_interaction_p_value": interaction_p,
                "novelty_conv_interaction_coef": round(conv_int_coef, 5),
                "novelty_conv_interaction_p_value": conv_int_p,
                "novelty_cm_interaction_coef": round(cm_int_coef, 4),
                "novelty_cm_interaction_p_value": cm_int_p,
            }])
            con.register("tmp_srm", srm_summary)
            con.execute("CREATE OR REPLACE TABLE exp_diagnostics AS SELECT * FROM tmp_srm")

        # ------------------------------------------------------------------
        # 6. Write reports/experiment_report.md
        # ------------------------------------------------------------------
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        city_ct_disp = city_ct.reset_index()
        city_ct_disp["free_delivery_pct"] = (
            city_ct_disp["free_delivery"] / (city_ct_disp["control"] + city_ct_disp["free_delivery"]) * 100
        ).round(2)

        novelty_verdict = (
            f"Statistically significant downward trend in lift detected (p = {fmt_p(interaction_p)}): "
            f"lift faded from about +{early_t['lift_pct']:.1f}% (W9–W10) to +{late_t['lift_pct']:.1f}% (W15–W16, not significant, p = {fmt_p(late_t['p_value'])})."
            if interaction_p < 0.05
            else "No statistically significant fade/growth in treatment lift over Weeks 9–16 (p >= 0.05)."
        )

        # Format city heterogeneity p-values cleanly
        city_disp = city_df.copy()
        city_disp["night_opu_p"] = city_disp["night_opu_p"].apply(fmt_p)
        city_disp["day_opu_p"] = city_disp["day_opu_p"].apply(fmt_p)
        city_disp["total_cm_user_p"] = city_disp["total_cm_user_p"].apply(fmt_p)

        weekly_disp = weekly_df.copy()
        weekly_disp["total_cm_p"] = weekly_disp["total_cm_p"].apply(fmt_p)

        md = f"""# M4 — Night Free-Delivery Experiment Report (Zippto Night Owl)

> Generated programmatically by `src/analyze_experiment.py` from DuckDB tables (`sql/04_experiment.sql`).
> **Denominator:** ALL **{n_total:,}** assigned users (`free_delivery`: **{n_trt:,}**, `control`: **{n_ctrl:,}**), including users with zero orders.

> [!IMPORTANT]
> **Critical scope limitation — what this experiment CANNOT tell us:**
> Both `free_delivery` and `control` had access to **night delivery (`00:00–04:00 IST`)**.
> Therefore, this A/B test isolates the causal effect of the **₹25 night delivery fee waiver** — it does **NOT** test whether launching night delivery itself builds a habit or adds net-new orders vs daytime. Likewise, the **85.72% night repeat rate** shows night buyers come back, **not** that those night orders are incremental over daytime orders.

## 1. Randomisation & Fee-Waiver Compliance Checks

### Sample Ratio Mismatch (SRM) & City Balance
- **Assignment split:** `free_delivery` = **{n_trt:,}** ({100.0 * n_trt / n_total:.2f}%), `control` = **{n_ctrl:,}** ({100.0 * n_ctrl / n_total:.2f}%) vs expected 50/50.
  - Chi-square = `{srm_chi2:.4f}`, **p = `{srm_p:.4f}`** ({'PASS — no SRM' if srm_p >= 0.05 else 'FAIL — SRM detected'}).
- **City balance:** Chi-square = `{city_chi2:.4f}` (df = {city_dof}), **p = `{city_p:.4f}`** ({'PASS' if city_p >= 0.05 else 'FAIL'}).

{md_table(city_ct_disp)}

### Pre-Launch Balance Checks (Weeks 1–8, before 28 Sep 2026)
{md_table(balance_df[['metric', 'control_mean', 'treatment_mean', 'abs_diff', 'ci95_low', 'ci95_high', 'p_value', 'significant_5pct', 'note']])}

### Fee-Waiver Compliance (100% Check)
{md_table(compliance)}

## 2. Treatment Effects (Post-Launch Weeks 9–16)

> **Primary estimand:** Intention-to-Treat (ITT) across **all 42,000 assigned users** (Welch two-sample t-test, 95% CIs). Rows marked `*` are conditional on buyers/orders and shown for diagnostics only (not causal ITT).

{md_table(effects_df[['metric', 'control_mean', 'treatment_mean', 'abs_diff', 'ci95_low', 'ci95_high', 'lift_pct', 'p_value', 'significant_5pct', 'note']])}

### Headline Rupee Impact of the Fee Waiver (Per Assigned User & Scaled)
- **Night variable CM / user effect:** `₹{night_cm_diff:.2f}` (95% CI `[₹{night_cm_lo:.2f}, ₹{night_cm_hi:.2f}]`) → on {n_trt:,} treated users: **`₹{night_cm_diff * n_trt:,.0f}`**; extrapolated to all {n_total:,} users: **`₹{night_cm_diff * n_total:,.0f}`**.
- **TOTAL (Day + Night) CM / user effect:** `₹{tot_cm_diff:.2f}` (95% CI `[₹{tot_cm_lo:.2f}, ₹{tot_cm_hi:.2f}]`) → on {n_trt:,} treated users: **`₹{tot_cm_diff * n_trt:,.0f}`**; extrapolated to all {n_total:,} users: **`₹{tot_cm_diff * n_total:,.0f}`**.
  *(Fixed night store cost of ₹2,060,800 does not change between arms, so Δ(variable CM/user) = Δ(full CM/user) identically.)*

### Robustness Check: Covariate-Adjusted Estimates (OLS, HC3 Robust SEs, All 42,000 Users)
{md_table(rob_df[['specification', 'coef', 'se_hc3', 'ci95_low', 'ci95_high', 'p_value', 'r_squared']])}

> Adjusting for pre-launch margin (`pre_cm_headline`), pre-launch orders (`pre_orders`), and `tenure_days_at_launch` (plus `city` and `pre_converted` as an extra check) confirms whether the small pre-launch imbalance in tenure/conversion affects our estimate.

## 3. Heterogeneity by City (ITT on All Assigned Users per City)

{md_table(city_disp)}

## 4. Weekly Novelty-Effect Check (Weeks 9–16)

{md_table(weekly_disp)}

### Novelty Trend Regression (User-Clustered SEs, `wk_idx = week_num - 9`)
- **Night orders/user** (`is_treatment × wk_idx`): coef = **`{interaction_coef:+.5f}` orders/user/week** (95% CI `[{interaction_ci[0]:+.5f}, {interaction_ci[1]:+.5f}]`), **p = `{fmt_p(interaction_p)}`**
- **Night conversion/user** (`is_treatment × wk_idx`): coef = **`{conv_int_coef:+.5f}` /week**, **p = `{fmt_p(conv_int_p)}`**
- **TOTAL CM/user** (`is_treatment × wk_idx`): coef = **`₹{cm_int_coef:+.4f}` /user/week**, **p = `{fmt_p(cm_int_p)}`**
- **Early (W9–W10) vs Late (W15–W16) lift on night orders/user:** W9–W10 = **`{early_t['lift_pct']:+.2f}%`** (p = `{fmt_p(early_t['p_value'])}`) vs W15–W16 = **`{late_t['lift_pct']:+.2f}%`** (p = `{fmt_p(late_t['p_value'])}`).
- **Interpretation:** {novelty_verdict}

## 5. Counterfactual Link to Unit Economics (No Waiver vs Actual)

{md_table(cf[['city', 'actual_ord_per_sn', 'actual_total_cm', 'actual_cm_per_order', 'cf_ord_per_sn', 'be_ord_per_sn_at_25_fee', 'cf_total_cm', 'cf_cm_per_order', 'pct_of_actual_loss_caused_by_waiver']].assign(pct_of_actual_loss_caused_by_waiver=lambda d: d['pct_of_actual_loss_caused_by_waiver'].apply(lambda v: 'turns profitable' if float(v) > 100.0 else f'{float(v):.2f}')))}
"""
        (REPORTS_DIR / "experiment_report.md").write_text(md, encoding="utf-8")
        print(f"Wrote {REPORTS_DIR / 'experiment_report.md'}")
    finally:
        con.close()


if __name__ == "__main__":
    run_experiment_analysis(write_db=True)
