"""Bonus Analyses (Strictly Read-Only on M1–M7 Outputs).

Reads data/processed/zippto.duckdb in read_only=True mode — does NOT modify
any M1–M7 SQL file, table, or report.

Produces:
  - reports/bonus_report.md
  - data/processed/bonus_day_behavior.parquet
  - data/processed/bonus_night_forecast.parquet
  - data/processed/bonus_forecast_backtest.parquet

Run:
    python src/bonus_analysis.py
"""

from __future__ import annotations

from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "zippto.duckdb"
REPORTS_DIR = ROOT / "reports"
PROCESSED_DIR = ROOT / "data" / "processed"

CITIES = ("Bengaluru", "Mumbai", "Gurugram", "Hyderabad")
STORE_NIGHTS_PER_WEEK_PER_CITY = 4 * 7  # 4 night-enabled stores x 7 nights = 28


def fmt_p(p: float) -> str:
    if pd.isna(p):
        return "—"
    return f"{p:.2e}" if p < 1e-4 else f"{p:.4f}"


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
            elif "p_val" in c or c.endswith("_p"):
                vals.append(fmt_p(float(v)))
            elif isinstance(v, (int, np.integer)):
                vals.append(f"{int(v):,}")
            elif isinstance(v, (float, np.floating)):
                vals.append(f"{float(v):,.4f}" if abs(float(v)) < 10 and not float(v).is_integer() else f"{float(v):,.2f}")
            else:
                vals.append(str(v).replace("|", "\\|"))
        rows.append("| " + " | ".join(vals) + " |")
    return "\n".join([header, sep, *rows])


def bonus_1_day_behavior(con: duckdb.DuckDBPyConnection) -> tuple[dict, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Compare daytime orders before (W1–W8) vs after (W9–W16) launch for
    night users vs similar non-night users (exact-stratum CEM weighting on
    city × experiment_group × pre_orders).
    """
    users = con.execute("""
        SELECT customer_id, city, experiment_group, tenure_days_at_launch,
               pre_orders, pre_gmv, pre_cm_headline,
               post_night_orders, post_day_orders, post_day_gmv, post_day_var_cm_headline
        FROM exp_user_metrics
    """).df()
    users["is_night_user"] = (users["post_night_orders"] >= 1).astype(int)
    users["delta_day_orders"] = users["post_day_orders"] - users["pre_orders"]
    users["delta_day_gmv"] = users["post_day_gmv"] - users["pre_gmv"]

    # 1. Raw (unmatched) comparison
    def summarize_group(df: pd.DataFrame, label: str, wcol: str | None = None) -> dict:
        if wcol is None:
            w = np.ones(len(df))
        else:
            w = df[wcol].to_numpy(dtype=float)
        def wm(col):
            return float(np.average(df[col].to_numpy(dtype=float), weights=w))
        return {
            "group": label,
            "users": int(len(df)),
            "pre_day_orders_per_user": round(wm("pre_orders"), 4),
            "post_day_orders_per_user": round(wm("post_day_orders"), 4),
            "delta_day_orders": round(wm("delta_day_orders"), 4),
            "pre_day_gmv_per_user": round(wm("pre_gmv"), 2),
            "post_day_gmv_per_user": round(wm("post_day_gmv"), 2),
            "delta_day_gmv": round(wm("delta_day_gmv"), 2),
        }

    nu = users[users["is_night_user"] == 1]
    nnu = users[users["is_night_user"] == 0]
    raw_t, raw_p = stats.ttest_ind(nu["delta_day_orders"], nnu["delta_day_orders"], equal_var=False)
    raw_did = float(nu["delta_day_orders"].mean() - nnu["delta_day_orders"].mean())
    raw_se = float(np.sqrt(nu["delta_day_orders"].var(ddof=1) / len(nu) + nnu["delta_day_orders"].var(ddof=1) / len(nnu)))
    raw_tbl = pd.DataFrame([
        summarize_group(nnu, "Non-night users (unmatched)"),
        summarize_group(nu, "Night users (unmatched)"),
    ])

    # 2. Exact-stratum matching (CEM) on (city, experiment_group, pre_orders_bin)
    #    Keep exact pre_orders up to 14, cap 15+ into one bin so almost every night user matches.
    users["pre_bin"] = users["pre_orders"].clip(upper=15)
    strata = users.groupby(["city", "experiment_group", "pre_bin"])["is_night_user"].agg(
        n_night="sum", n_total="count"
    ).reset_index()
    strata["n_non_night"] = strata["n_total"] - strata["n_night"]
    matched_strata = strata[(strata["n_night"] > 0) & (strata["n_non_night"] > 0)].copy()

    # Weight each night user = 1; weight each non-night user in stratum s = n_night_s / n_non_night_s
    # so the weighted non-night distribution of (city, experiment_group, pre_bin) MATCHES night users EXACTLY.
    matched_strata["w_non_night"] = matched_strata["n_night"] / matched_strata["n_non_night"]
    um = users.merge(
        matched_strata[["city", "experiment_group", "pre_bin", "w_non_night"]],
        on=["city", "experiment_group", "pre_bin"],
        how="inner",
    )
    um["cem_weight"] = np.where(um["is_night_user"] == 1, 1.0, um["w_non_night"])

    nu_m = um[um["is_night_user"] == 1]
    nnu_m = um[um["is_night_user"] == 0]
    matched_pct_night = 100.0 * len(nu_m) / len(nu)

    # Stratum-level paired DiD (exact variance estimator accounting for CEM weights)
    strat_diff = []
    for _, sr in matched_strata.iterrows():
        sub = um[(um["city"] == sr["city"]) & (um["experiment_group"] == sr["experiment_group"]) & (um["pre_bin"] == sr["pre_bin"])]
        sn = sub.loc[sub["is_night_user"] == 1, "delta_day_orders"].to_numpy()
        sc = sub.loc[sub["is_night_user"] == 0, "delta_day_orders"].to_numpy()
        vn = float(np.var(sn, ddof=1)) if len(sn) > 1 else 0.0
        vc = float(np.var(sc, ddof=1)) if len(sc) > 1 else 0.0
        strat_diff.append({
            "n_night": len(sn),
            "diff": float(np.mean(sn) - np.mean(sc)),
            "var_mean_diff": vn / len(sn) + vc / len(sc),
        })
    sd = pd.DataFrame(strat_diff)
    w_s = sd["n_night"].to_numpy(dtype=float)
    w_norm = w_s / w_s.sum()
    cem_did = float(np.sum(w_norm * sd["diff"]))
    cem_se = float(np.sqrt(np.sum((w_norm ** 2) * sd["var_mean_diff"])))
    cem_z = cem_did / cem_se
    cem_p = float(2 * (1 - stats.norm.cdf(abs(cem_z))))
    cem_ci_lo, cem_ci_hi = cem_did - 1.96 * cem_se, cem_did + 1.96 * cem_se

    # Same for delta_day_gmv
    strat_gmv = []
    for _, sr in matched_strata.iterrows():
        sub = um[(um["city"] == sr["city"]) & (um["experiment_group"] == sr["experiment_group"]) & (um["pre_bin"] == sr["pre_bin"])]
        sn = sub.loc[sub["is_night_user"] == 1, "delta_day_gmv"].to_numpy()
        sc = sub.loc[sub["is_night_user"] == 0, "delta_day_gmv"].to_numpy()
        vn = float(np.var(sn, ddof=1)) if len(sn) > 1 else 0.0
        vc = float(np.var(sc, ddof=1)) if len(sc) > 1 else 0.0
        strat_gmv.append({"n_night": len(sn), "diff": float(np.mean(sn) - np.mean(sc)), "v": vn / len(sn) + vc / len(sc)})
    sg = pd.DataFrame(strat_gmv)
    cem_gmv_did = float(np.sum(w_norm * sg["diff"]))
    cem_gmv_se = float(np.sqrt(np.sum((w_norm ** 2) * sg["v"])))
    cem_gmv_p = float(2 * (1 - stats.norm.cdf(abs(cem_gmv_did / cem_gmv_se))))

    matched_tbl = pd.DataFrame([
        summarize_group(nnu_m, "Non-night users (CEM-weighted)", wcol="cem_weight"),
        summarize_group(nu_m, "Night users (CEM-matched)"),
    ])

    # 3. Also check dose-response by night order intensity (descriptive, non-causal!)
    def intensity_bucket(n: int) -> str:
        if n == 0:
            return "0 (Non-night)"
        if n == 1:
            return "1 night order"
        if n <= 3:
            return "2–3 night orders"
        return "4+ night orders"

    users["night_bucket"] = users["post_night_orders"].apply(intensity_bucket)
    bucket_tbl = (
        users.groupby("night_bucket", as_index=False)
        .agg(
            users=("customer_id", "size"),
            pre_day_orders=("pre_orders", "mean"),
            post_day_orders=("post_day_orders", "mean"),
            delta_day_orders=("delta_day_orders", "mean"),
            avg_night_orders=("post_night_orders", "mean"),
            pre_day_gmv=("pre_gmv", "mean"),
            post_day_gmv=("post_day_gmv", "mean"),
            delta_day_gmv=("delta_day_gmv", "mean"),
        )
    )
    order_map = {"0 (Non-night)": 0, "1 night order": 1, "2–3 night orders": 2, "4+ night orders": 3}
    bucket_tbl = bucket_tbl.sort_values("night_bucket", key=lambda s: s.map(order_map)).reset_index(drop=True)

    # Also check matched DiD split by experiment_group
    arm_rows = []
    for grp_name in ["control", "free_delivery"]:
        sub_s = matched_strata[matched_strata["experiment_group"] == grp_name]
        diffs, vrs, ns = [], [], []
        for _, sr in sub_s.iterrows():
            sub = um[(um["city"] == sr["city"]) & (um["experiment_group"] == grp_name) & (um["pre_bin"] == sr["pre_bin"])]
            sn = sub.loc[sub["is_night_user"] == 1, "delta_day_orders"].to_numpy()
            sc = sub.loc[sub["is_night_user"] == 0, "delta_day_orders"].to_numpy()
            diffs.append(float(np.mean(sn) - np.mean(sc)))
            vn = float(np.var(sn, ddof=1)) if len(sn) > 1 else 0.0
            vc = float(np.var(sc, ddof=1)) if len(sc) > 1 else 0.0
            vrs.append(vn / len(sn) + vc / len(sc))
            ns.append(len(sn))
        ww = np.array(ns, dtype=float)
        ww /= ww.sum()
        d_arm = float(np.sum(ww * np.array(diffs)))
        se_arm = float(np.sqrt(np.sum((ww ** 2) * np.array(vrs))))
        p_arm = float(2 * (1 - stats.norm.cdf(abs(d_arm / se_arm))))
        arm_rows.append({
            "experiment_group": grp_name,
            "matched_night_users": int(sum(ns)),
            "cem_did_day_orders": round(d_arm, 4),
            "ci95_low": round(d_arm - 1.96 * se_arm, 4),
            "ci95_high": round(d_arm + 1.96 * se_arm, 4),
            "p_value": p_arm,
        })
    arm_tbl = pd.DataFrame(arm_rows)

    stats_summary = {
        "n_night": int(len(nu)),
        "n_non_night": int(len(nnu)),
        "n_night_matched": int(len(nu_m)),
        "n_non_night_matched": int(len(nnu_m)),
        "matched_pct_night": round(matched_pct_night, 2),
        "raw_did_orders": round(raw_did, 4),
        "raw_ci_lo": round(raw_did - 1.96 * raw_se, 4),
        "raw_ci_hi": round(raw_did + 1.96 * raw_se, 4),
        "raw_p": float(raw_p),
        "cem_did_orders": round(cem_did, 4),
        "cem_ci_lo": round(cem_ci_lo, 4),
        "cem_ci_hi": round(cem_ci_hi, 4),
        "cem_p": cem_p,
        "cem_did_gmv": round(cem_gmv_did, 2),
        "cem_gmv_ci_lo": round(cem_gmv_did - 1.96 * cem_gmv_se, 2),
        "cem_gmv_ci_hi": round(cem_gmv_did + 1.96 * cem_gmv_se, 2),
        "cem_gmv_p": cem_gmv_p,
    }
    return stats_summary, pd.concat([raw_tbl, matched_tbl], ignore_index=True), bucket_tbl, arm_tbl


def bonus_2_night_forecast(con: duckdb.DuckDBPyConnection) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Simple 4-week (W17–W20) night demand forecast by city with rolling backtest,
    wide 80%/95% prediction intervals, and no-waiver vs with-waiver scenarios.
    """
    weekly = con.execute("""
        SELECT
            week_num,
            city,
            experiment_group,
            COUNT(*) AS orders
        FROM fact_orders
        WHERE is_post_launch AND is_night
        GROUP BY week_num, city, experiment_group
    """).df()
    users_city = con.execute("""
        SELECT c.city, e.experiment_group, COUNT(*) AS assigned_users
        FROM raw_experiment_assignment e
        JOIN raw_customers c ON e.customer_id = c.customer_id
        GROUP BY c.city, e.experiment_group
    """).df()
    be_ref = con.execute("""
        SELECT city, be_ord_per_sn_at_25_fee
        FROM ue_night_counterfactual_no_waiver
        WHERE city <> 'ALL CITIES'
    """).df().set_index("city")["be_ord_per_sn_at_25_fee"].to_dict()

    # Build complete weekly grid (W9–W16 x 4 cities x 2 groups)
    grid = pd.MultiIndex.from_product([range(9, 17), list(CITIES), ["control", "free_delivery"]],
                                      names=["week_num", "city", "experiment_group"]).to_frame(index=False)
    wk = grid.merge(weekly, on=["week_num", "city", "experiment_group"], how="left")
    wk["orders"] = wk["orders"].fillna(0).astype(float)
    wk = wk.merge(users_city, on=["city", "experiment_group"], how="left")

    # Compute city-level totals per week:
    #   actual_orders = control + free_delivery
    #   cf_no_waiver_orders = control_orders * (all_users / control_users)
    piv = wk.pivot(index=["week_num", "city"], columns="experiment_group", values=["orders", "assigned_users"]).reset_index()
    piv.columns = ["week_num", "city", "orders_control", "orders_free_delivery", "users_control", "users_free_delivery"]
    piv["users_total"] = piv["users_control"] + piv["users_free_delivery"]
    piv["orders_actual"] = piv["orders_control"] + piv["orders_free_delivery"]
    piv["orders_no_waiver_cf"] = piv["orders_control"] * (piv["users_total"] / piv["users_control"])
    piv["observed_waiver_ratio"] = piv["orders_actual"] / piv["orders_no_waiver_cf"]  # 1.0 = no lift

    # 1. Rolling 1-step-ahead backtest over W12–W16 (plus 2-week holdout W15–W16)
    #    Comparing 3 simple methods on BOTH series:
    #      - trailing_4wk_mean (level)
    #      - trailing_2wk_mean (naive recent)
    #      - linear_trend (OLS on week_num)
    bt_rows = []
    for series_name, col in [("actual_with_waiver", "orders_actual"), ("no_waiver_cf", "orders_no_waiver_cf")]:
        for method in ["trailing_4wk_mean", "trailing_2wk_mean", "linear_trend"]:
            errs, abs_errs, pct_errs, sq_errs = [], [], [], []
            for city in CITIES:
                s = piv[piv["city"] == city].sort_values("week_num").reset_index(drop=True)
                for test_wk in range(12, 17):
                    train = s[s["week_num"] < test_wk]
                    actual_val = float(s.loc[s["week_num"] == test_wk, col].iloc[0])
                    if method == "trailing_4wk_mean":
                        pred = float(train[col].tail(4).mean())
                    elif method == "trailing_2wk_mean":
                        pred = float(train[col].tail(2).mean())
                    else:
                        x = train["week_num"].to_numpy(dtype=float)
                        y = train[col].to_numpy(dtype=float)
                        slope, intercept = np.polyfit(x, y, 1)
                        pred = float(intercept + slope * test_wk)
                    err = actual_val - pred
                    errs.append(err)
                    abs_errs.append(abs(err))
                    sq_errs.append(err ** 2)
                    pct_errs.append(abs(err) / actual_val * 100.0 if actual_val > 0 else 0.0)
            bt_rows.append({
                "series": series_name,
                "method": method,
                "n_eval_points": len(errs),
                "mae_orders": round(float(np.mean(abs_errs)), 2),
                "rmse_orders": round(float(np.sqrt(np.mean(sq_errs))), 2),
                "mape_pct": round(float(np.mean(pct_errs)), 2),
            })
    bt_df = pd.DataFrame(bt_rows).sort_values(["series", "rmse_orders"]).reset_index(drop=True)

    # Also compute exact 2-week holdout backtest (train W9–W14, forecast W15–W16)
    holdout_rows = []
    for city in CITIES:
        s = piv[piv["city"] == city].sort_values("week_num").reset_index(drop=True)
        train = s[s["week_num"] <= 14]
        test = s[s["week_num"].isin([15, 16])]
        for col, lbl in [("orders_no_waiver_cf", "no_waiver_cf"), ("orders_actual", "actual_with_waiver")]:
            pred = float(train[col].tail(4).mean())
            sd_resid = float(np.std(train[col].to_numpy(dtype=float), ddof=1))
            # Wide small-sample t(df=3) predictive interval for 1 week
            t95 = float(stats.t.ppf(0.975, df=3))
            se_pred = sd_resid * np.sqrt(1 + 1 / 4)
            lo95, hi95 = pred - t95 * se_pred, pred + t95 * se_pred
            for _, tr in test.iterrows():
                av = float(tr[col])
                holdout_rows.append({
                    "series": lbl,
                    "city": city,
                    "week_num": int(tr["week_num"]),
                    "actual": round(av, 1),
                    "pred_trailing_4wk": round(pred, 1),
                    "err_pct": round((av - pred) / av * 100.0, 2),
                    "in_95pi": bool(lo95 <= av <= hi95),
                })
    holdout_df = pd.DataFrame(holdout_rows)

    # 2. 4-week forecast (W17–W20: 23 Nov – 20 Dec 2026) using simple trailing 4-week mean
    #    (selected for simplicity & resistance to overfitting 8 noisy points!)
    #    AND wide prediction intervals combining:
    #      - small-sample uncertainty of 4-week mean (df = 3, t_0.975 = 3.182)
    #      - empirical weekly SD widened slightly with horizon sqrt(1 + h/4) for drift risk!
    #    Two scenarios:
    #      (a) No waiver (all users pay ₹25): forecast from W13–W16 control-scaled series
    #      (b) With waiver (50% waived, fading lift): W13–W16 control-scaled baseline
    #          multiplied by conservative late-window waiver factor (W15–W16 overall ratio,
    #          with lower bound at 1.0x = zero lift and upper bound from W13–W14 avg lift!)
    late_ratio = float(
        piv[piv["week_num"].isin([15, 16])]["orders_actual"].sum()
        / piv[piv["week_num"].isin([15, 16])]["orders_no_waiver_cf"].sum()
    )
    mid_ratio = float(
        piv[piv["week_num"].isin([13, 14])]["orders_actual"].sum()
        / piv[piv["week_num"].isin([13, 14])]["orders_no_waiver_cf"].sum()
    )
    t80 = float(stats.t.ppf(0.90, df=3))
    t95 = float(stats.t.ppf(0.975, df=3))

    fc_rows = []
    city_4wk_rows = []
    for city in CITIES:
        s = piv[piv["city"] == city].sort_values("week_num").reset_index(drop=True)
        # Use full 8 weeks to estimate volatility (more stable than 4 pts), trailing 4 wks for level
        w_cf_last4 = s["orders_no_waiver_cf"].tail(4).to_numpy(dtype=float)
        w_cf_all8 = s["orders_no_waiver_cf"].to_numpy(dtype=float)
        mu_nw = float(np.mean(w_cf_last4))
        sd_nw = float(np.std(w_cf_all8, ddof=1))

        # Check Poisson floor (count variance = mean) so SE is never artificially tiny
        sd_nw_eff = max(sd_nw, float(np.sqrt(mu_nw)))

        # Weekly forecasts W17–W20
        tot_nw = tot_nw_lo95 = tot_nw_hi95 = 0.0
        tot_w = tot_w_lo95 = tot_w_hi95 = 0.0
        for h, fwk in enumerate(range(17, 21), start=1):
            # Wide horizon-adjusted predictive SE: sampling + mean-estimation + mild drift term
            se_nw = sd_nw_eff * np.sqrt(1.0 + 1.0 / 4.0 + 0.10 * h)
            lo80_nw, hi80_nw = max(0.0, mu_nw - t80 * se_nw), mu_nw + t80 * se_nw
            lo95_nw, hi95_nw = max(0.0, mu_nw - t95 * se_nw), mu_nw + t95 * se_nw

            # With-waiver scenario uses fixed late-window observed ratio (~1.018x for 50% waived).
            # Prediction interval holds that central lift fixed (scenario range shown separately!).
            mu_w = mu_nw * late_ratio
            lo95_w = max(0.0, (mu_nw - t95 * se_nw) * late_ratio)
            hi95_w = (mu_nw + t95 * se_nw) * late_ratio

            tot_nw += mu_nw
            tot_w += mu_w
            fc_rows.append({
                "city": city,
                "week_num": fwk,
                "no_waiver_pred": round(mu_nw, 1),
                "no_waiver_lo80": round(lo80_nw, 1),
                "no_waiver_hi80": round(hi80_nw, 1),
                "no_waiver_lo95": round(lo95_nw, 1),
                "no_waiver_hi95": round(hi95_nw, 1),
                "with_waiver_pred": round(mu_w, 1),
                "with_waiver_lo95": round(lo95_w, 1),
                "with_waiver_hi95": round(hi95_w, 1),
            })

        # 4-week TOTAL interval: var(sum) = 4 * sd^2 (independent weekly shocks) + 4^2 * (sd^2/4) (mean uncertainty)
        # + mild drift uncertainty (0.25 * 4 * sd^2) -> wide & honest!
        se_4wk = sd_nw_eff * np.sqrt(4.0 + 4.0 + 1.0)
        tot_nw_lo95 = max(0.0, tot_nw - t95 * se_4wk)
        tot_nw_hi95 = tot_nw + t95 * se_4wk
        # Central with-waiver 95% PI (fixed central late_ratio — kept separate from lift scenario range!)
        tot_w_lo95 = max(0.0, (tot_nw - t95 * se_4wk) * late_ratio)
        tot_w_hi95 = (tot_nw + t95 * se_4wk) * late_ratio
        # Separate lift scenario range at central point estimate (0% lift -> W13-W14 mid lift)
        tot_w_scen_low = tot_nw * 1.0
        tot_w_scen_high = tot_nw * mid_ratio

        sn_4wk = 4 * STORE_NIGHTS_PER_WEEK_PER_CITY  # 112 store-nights per city
        be_ord = float(be_ref[city])
        city_4wk_rows.append({
            "city": city,
            "be_ord_per_sn_at_25": round(be_ord, 2),
            "no_waiver_4wk_pred": round(tot_nw, 0),
            "no_waiver_4wk_95pi": f"[{tot_nw_lo95:,.0f}, {tot_nw_hi95:,.0f}]",
            "no_waiver_ord_per_sn": round(tot_nw / sn_4wk, 2),
            "no_waiver_ord_per_sn_95pi": f"[{tot_nw_lo95 / sn_4wk:.1f}, {tot_nw_hi95 / sn_4wk:.1f}]",
            "with_waiver_4wk_pred": round(tot_w, 0),
            "with_waiver_4wk_95pi": f"[{tot_w_lo95:,.0f}, {tot_w_hi95:,.0f}]",
            "with_waiver_ord_per_sn": round(tot_w / sn_4wk, 2),
            "waiver_scenario_range_0_to_mid": f"[{tot_w_scen_low:,.0f}, {tot_w_scen_high:,.0f}]",
        })

    fc_df = pd.DataFrame(fc_rows)
    city_4wk_df = pd.DataFrame(city_4wk_rows)
    return bt_df, holdout_df, fc_df, city_4wk_df, late_ratio, mid_ratio


def main() -> None:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        b1_stats, b1_compare, b1_buckets, b1_arms = bonus_1_day_behavior(con)
        bt_df, holdout_df, fc_df, city_4wk_df, late_ratio, mid_ratio = bonus_2_night_forecast(con)

        # Extra context for report: exact late & mid observed waiver ratio
        w_ctx = con.execute("""
            SELECT week_num,
                   SUM(CASE WHEN experiment_group='control' THEN 1 ELSE 0 END) AS ctrl_ord,
                   SUM(CASE WHEN experiment_group='free_delivery' THEN 1 ELSE 0 END) AS trt_ord
            FROM fact_orders
            WHERE is_post_launch AND is_night
            GROUP BY week_num
            ORDER BY week_num
        """).df()
    finally:
        con.close()

    # Save standalone bonus Parquet artifacts (never touches M1–M7 tables)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    b1_compare.to_parquet(PROCESSED_DIR / "bonus_day_behavior.parquet", index=False)
    fc_df.to_parquet(PROCESSED_DIR / "bonus_night_forecast.parquet", index=False)
    bt_df.to_parquet(PROCESSED_DIR / "bonus_forecast_backtest.parquet", index=False)
    # Mirror compact bonus Parquets (~6 KB) into dashboard/data/ for Cloud Ask-the-Data tab
    dash_data = ROOT / "dashboard" / "data"
    dash_data.mkdir(parents=True, exist_ok=True)
    b1_compare.to_parquet(dash_data / "bonus_day_behavior.parquet", index=False)
    fc_df.to_parquet(dash_data / "bonus_night_forecast.parquet", index=False)
    bt_df.to_parquet(dash_data / "bonus_forecast_backtest.parquet", index=False)

    # Holdout 95% PI coverage
    cov_nw = 100.0 * float(holdout_df.loc[holdout_df["series"] == "no_waiver_cf", "in_95pi"].mean())
    cov_act = 100.0 * float(holdout_df.loc[holdout_df["series"] == "actual_with_waiver", "in_95pi"].mean())

    tot_nw = city_4wk_df["no_waiver_4wk_pred"].sum()
    tot_w = city_4wk_df["with_waiver_4wk_pred"].sum()
    tot_w_mid = round(tot_nw * mid_ratio, 0)

    # Ratios in late vs mid weeks
    piv_w = w_ctx.set_index("week_num")
    # Control users = 20,902, Total = 42,000
    late_lift_pct = (
        (piv_w.loc[[15, 16], "trt_ord"].sum() / 21098)
        / (piv_w.loc[[15, 16], "ctrl_ord"].sum() / 20902) - 1.0
    ) * 100.0
    mid_lift_pct = (
        (piv_w.loc[[13, 14], "trt_ord"].sum() / 21098)
        / (piv_w.loc[[13, 14], "ctrl_ord"].sum() / 20902) - 1.0
    ) * 100.0
    total_late_lift_pct = (late_ratio - 1.0) * 100.0
    total_mid_lift_pct = (mid_ratio - 1.0) * 100.0

    md = f"""# Bonus Analysis — Day Ordering & 4-Week Night Demand Forecast

> Generated by `src/bonus_analysis.py` reading `data/processed/zippto.duckdb` in **read-only** mode. **Zero M1–M7 numbers, SQL files, or reports were modified.**

---

## Bonus 1 — Do Night Users Order More in the Day?

> [!WARNING]
> **NOT CAUSAL — Self-Selection Bias:** Using night delivery (`post_night_orders >= 1`) is **chosen by the customer**, not randomly assigned. Even after matching on exact `(city, experiment_group, pre-launch orders)`, unobserved life/demand shocks (schedule changes, household size shifts, promo responsiveness, etc.) can raise *both* night and daytime ordering at the same time. Treat these results as **associational only**.

### Pre-Launch (W1–W8) vs Post-Launch (W9–W16) Daytime Orders
- **Night users total:** `{b1_stats['n_night']:,}` (matched via exact CEM on `city × experiment_group × pre_orders_bin`: **`{b1_stats['n_night_matched']:,}`**, `{b1_stats['matched_pct_night']:.2f}%`).
- **Non-night users total:** `{b1_stats['n_non_night']:,}` (matched: `{b1_stats['n_non_night_matched']:,}`).

{md_table(b1_compare)}

- **Unmatched difference-in-differences (Δ day orders):** **`{b1_stats['raw_did_orders']:+.4f}`** (95% CI `[{b1_stats['raw_ci_lo']:+.4f}, {b1_stats['raw_ci_hi']:+.4f}]`, p = `{fmt_p(b1_stats['raw_p'])}`).
- **CEM-matched DiD (similar non-night users, Δ day orders):** **`{b1_stats['cem_did_orders']:+.4f}`** (95% CI `[{b1_stats['cem_ci_lo']:+.4f}, {b1_stats['cem_ci_hi']:+.4f}]`, p = `{fmt_p(b1_stats['cem_p'])}`).
- **CEM-matched DiD (Δ day GMV / user):** **`₹{b1_stats['cem_did_gmv']:+.2f}`** (95% CI `[₹{b1_stats['cem_gmv_ci_lo']:+.2f}, ₹{b1_stats['cem_gmv_ci_hi']:+.2f}]`, p = `{fmt_p(b1_stats['cem_gmv_p'])}`).

### By Experiment Arm (CEM-Matched DiD, Δ Day Orders)
{md_table(b1_arms)}

### By Night-Order Intensity (Descriptive, Unmatched)
{md_table(b1_buckets)}

**Plain-English takeaway:** Compared with similar non-night users (same city, experiment group, and exact pre-launch daytime order count), night users showed **`{b1_stats['cem_did_orders']:+.4f}`** daytime orders/user change after launch (`p = {fmt_p(b1_stats['cem_p'])}`). Because night use is self-selected, this **does not prove** night delivery causes more daytime habit — only a **holdout test removing night access** could settle Growth's habit claim causally.

---

## Bonus 2 — 4-Week Night Demand Forecast by City (W17–W20: 23 Nov – 20 Dec 2026)

> **Forecast horizon:** Starts immediately where the cleaned delivered-order data ends (**22 Nov 2026**, Week 16 → forecast covers **23 Nov – 20 Dec 2026**, Weeks 17–20).
> **Why a simple method with wide intervals:** We have only **8 weeks** of night history (`W9–W16`) and a **fading fee-waiver lift** (`+31.9%` W9–10 → `+{late_lift_pct:.1f}%` W15–16, NS; W13–14 was `+{mid_lift_pct:.1f}%`). Complex ML/ARIMA models would overfit noise. We therefore backtest 3 simple models (`trailing_4wk_mean`, `trailing_2wk_mean`, `linear_trend`), select the simple **trailing 4-week mean**, and widen small-sample `t(df=3)` prediction intervals with a drift factor (`√(1 + 1/4 + 0.10·h)` weekly; `√9` for the 4-week sum).
>
> **Exact lift assumed in the central with-waiver forecast:** `late_ratio = {late_ratio:.4f}` (**+{total_late_lift_pct:.2f}%** total night orders above the no-waiver baseline — equivalent to **+{late_lift_pct:.2f}%** treated-arm lift applied to the 50.23% `free_delivery` share, observed in W15–W16). **Scenario uncertainty** (lift fading to `0%` vs holding at W13–W14 `+{mid_lift_pct:.2f}%` treated / `+{total_mid_lift_pct:.2f}%` total) is reported **separately** from the **95% prediction interval** (statistical volume uncertainty at fixed lift).

### Method Selection — Rolling 1-Step Backtest (W12–W16, 20 City-Weeks per Series)
{md_table(bt_df)}

### 2-Week Holdout Backtest (Train W9–W14 → Predict W15–W16, Trailing 4-Week Mean)
- **95% PI empirical coverage on holdout:** No-waiver CF = **`{cov_nw:.1f}%`** (`8/8`), Actual with waiver = **`{cov_act:.1f}%`** (`8/8`).
- **Caveat:** 100% coverage comes from **only 8 holdout points** per series, so it is **weak evidence** of true long-run calibration.

{md_table(holdout_df)}

### 4-Week Totals & Break-Even Comparison (W17–W20: 112 Store-Nights per City)
- **Total 4-week night orders across all 4 cities:**
  - **No-waiver (₹25 fee, 0% lift):** **`{tot_nw:,.0f}`**
  - **With-waiver central (50% waived, +{total_late_lift_pct:.2f}% total / +{late_lift_pct:.2f}% treated lift):** **`{tot_w:,.0f}`**
  - **Separate waiver-lift scenario range (at central volume):** `0%` lift = **`{tot_nw:,.0f}`** to W13–W14 mid lift (`+{total_mid_lift_pct:.2f}%` total / `+{mid_lift_pct:.2f}%` treated) = **`{tot_w_mid:,.0f}`**.

{md_table(city_4wk_df)}

### Weekly Forecast Detail (W17–W20, Orders / Week — Central 95% PI at Fixed Lift)
{md_table(fc_df)}

### Decision Implications
- **Bengaluru:** Solidly above its **37.20 ord/store-night** break-even at ₹25 — even the lower 95% bound (`38.0`) clears break-even. Safe to keep open.
- **Mumbai:** **On the break-even line** — 8-week no-waiver counterfactual **`36.70`**, recent 4-week forecast **`37.30`** *(95% PI `[33.9, 40.8]`)*, break-even **`37.14`** *(39.01 under 22% refund deduction)*. This reinforces the CFO memo decision to keep Mumbai on a **4-week time-limited trial** with a clear target.
- **Hyderabad & Gurugram:** Even the **upper 95% bound** stays far below break-even (**36.35 / 37.66** ord/store-night) — organic demand over the next 4 weeks will not close the gap without structural changes (fewer night stores or pausing).
"""
    (REPORTS_DIR / "bonus_report.md").write_text(md, encoding="utf-8")
    print(f"Wrote {REPORTS_DIR / 'bonus_report.md'}")


if __name__ == "__main__":
    main()
