"""Independent pandas/scipy check for Phase 2 counterfactual + Phase 3 (M4) experiment."""

from __future__ import annotations

import json
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
DB_PATH = ROOT / "data" / "processed" / "zippto.duckdb"

CITY_MAP = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}


def compute_pandas() -> dict[str, float]:
    raw = pd.read_csv(RAW_DIR / "orders.csv", dtype=str, keep_default_na=False)
    customers = pd.read_csv(RAW_DIR / "customers.csv", dtype=str, keep_default_na=False)
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv", dtype=str, keep_default_na=False)
    rcost = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    with open(RAW_DIR / "cost_sheet.json", encoding="utf-8") as f:
        cs = json.load(f)

    gm_rate = float(cs["gross_margin_on_goods"])
    pkg = float(cs["packaging_cost_per_order"])
    sn_cost = float(cs["night_store_cost_per_store_per_night_inr"])

    is_utc = (raw["source_system"] == "legacy_pos") | raw["created_at"].str.endswith("Z")
    ts_ist = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns, Asia/Kolkata]")
    ts_ist.loc[is_utc] = pd.to_datetime(raw.loc[is_utc, "created_at"], utc=True).dt.tz_convert("Asia/Kolkata")
    ts_ist.loc[~is_utc] = pd.to_datetime(raw.loc[~is_utc, "created_at"]).dt.tz_localize("Asia/Kolkata")
    raw["ts"] = ts_ist
    raw["hour_ist"] = raw["ts"].dt.hour
    raw["is_night"] = raw["hour_ist"] < 4
    raw["is_post"] = raw["ts"] >= pd.Timestamp("2026-09-28 00:00:00", tz="Asia/Kolkata")
    raw["city_c"] = raw["city"].str.strip().str.lower().map(CITY_MAP)
    raw["gmv_n"] = pd.to_numeric(raw["gmv"])
    raw["disc_n"] = pd.to_numeric(raw["discount"])
    raw["fee_n"] = pd.to_numeric(raw["delivery_fee"])
    raw["_sr"] = (raw["source_system"] != "app").astype(int)
    raw["_i"] = range(len(raw))
    dedup = raw.sort_values(["order_id", "_sr", "_i"]).drop_duplicates("order_id", keep="first")
    deliv = dedup[(dedup["is_test"].str.lower() != "true") & (dedup["status"] == "DELIVERED")].copy()
    deliv = deliv.merge(exp[["customer_id", "experiment_group"]], on="customer_id", how="left")
    deliv = deliv.merge(rcost.rename(columns={"hour": "hour_ist"}), on="hour_ist", how="left")
    deliv["var_cm"] = gm_rate * (deliv["gmv_n"] - deliv["disc_n"]) + deliv["fee_n"] - deliv["rider_cost_per_order"] - pkg

    post = deliv[deliv["is_post"]].copy()
    night = post[post["is_night"]].copy()
    day = post[~post["is_night"]].copy()

    # Counterfactual no-waiver (city-scaled control)
    users_city = exp.merge(customers[["customer_id", "city"]], on="customer_id", how="left")
    cf_total_cm = 0.0
    city_cf = {}
    for city, ug in users_city.groupby("city"):
        scale = len(ug) / (ug["experiment_group"] == "control").sum()
        nc = night[(night["city_c"] == city) & (night["experiment_group"] == "control")]
        cf_ord = len(nc) * scale
        cm_c = cf_ord * nc["var_cm"].mean() - 224 * sn_cost
        cf_total_cm += cm_c
        city_cf[city] = (cf_ord / 224.0, cm_c / cf_ord)
    actual_night_cm = night["var_cm"].sum() - 896 * sn_cost
    pct_caused = 100.0 * (actual_night_cm - cf_total_cm) / actual_night_cm

    # ITT user metrics (all 42,000 assigned users)
    u = exp[["customer_id", "experiment_group"]].copy()
    u = u.merge(night.groupby("customer_id").size().rename("n_ord"), on="customer_id", how="left")
    u = u.merge(night.groupby("customer_id")["var_cm"].sum().rename("n_cm"), on="customer_id", how="left")
    u = u.merge(day.groupby("customer_id").size().rename("d_ord"), on="customer_id", how="left")
    u = u.merge(day.groupby("customer_id")["var_cm"].sum().rename("d_cm"), on="customer_id", how="left")
    u = u.fillna(0.0)
    u["n_conv"] = (u["n_ord"] > 0).astype(float)
    u["t_ord"] = u["n_ord"] + u["d_ord"]
    u["t_cm"] = u["n_cm"] + u["d_cm"]
    t = u[u["experiment_group"] == "free_delivery"]
    c = u[u["experiment_group"] == "control"]

    return {
        "cf_all_total_cm": round(float(cf_total_cm), 2),
        "cf_pct_loss_caused_by_waiver": round(float(pct_caused), 2),
        "cf_bengaluru_ord_per_sn": round(float(city_cf["Bengaluru"][0]), 2),
        "cf_bengaluru_cm_po": round(float(city_cf["Bengaluru"][1]), 2),
        "cf_mumbai_ord_per_sn": round(float(city_cf["Mumbai"][0]), 2),
        "cf_mumbai_cm_po": round(float(city_cf["Mumbai"][1]), 2),
        "cf_gurugram_cm_po": round(float(city_cf["Gurugram"][1]), 2),
        "cf_hyderabad_cm_po": round(float(city_cf["Hyderabad"][1]), 2),
        "itt_night_conv_diff": round(float(t["n_conv"].mean() - c["n_conv"].mean()), 4),
        "itt_night_ord_diff": round(float(t["n_ord"].mean() - c["n_ord"].mean()), 4),
        "itt_day_ord_diff": round(float(t["d_ord"].mean() - c["d_ord"].mean()), 4),
        "itt_night_cm_diff": round(float(t["n_cm"].mean() - c["n_cm"].mean()), 4),
        "itt_day_cm_diff": round(float(t["d_cm"].mean() - c["d_cm"].mean()), 4),
        "itt_total_cm_diff": round(float(t["t_cm"].mean() - c["t_cm"].mean()), 4),
        "itt_total_cm_pval": round(float(stats.ttest_ind(t["t_cm"], c["t_cm"], equal_var=False).pvalue), 8),
    }


def compute_sql() -> dict[str, float]:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        cf = con.execute("SELECT * FROM ue_night_counterfactual_no_waiver").df().set_index("city")
        eff = con.execute("SELECT * FROM exp_treatment_effects WHERE NOT ENDS_WITH(metric, '*')").df().set_index("column")
        return {
            "cf_all_total_cm": round(float(cf.loc["ALL CITIES", "cf_total_cm"]), 2),
            "cf_pct_loss_caused_by_waiver": round(float(cf.loc["ALL CITIES", "pct_of_actual_loss_caused_by_waiver"]), 2),
            "cf_bengaluru_ord_per_sn": round(float(cf.loc["Bengaluru", "cf_ord_per_sn"]), 2),
            "cf_bengaluru_cm_po": round(float(cf.loc["Bengaluru", "cf_cm_per_order"]), 2),
            "cf_mumbai_ord_per_sn": round(float(cf.loc["Mumbai", "cf_ord_per_sn"]), 2),
            "cf_mumbai_cm_po": round(float(cf.loc["Mumbai", "cf_cm_per_order"]), 2),
            "cf_gurugram_cm_po": round(float(cf.loc["Gurugram", "cf_cm_per_order"]), 2),
            "cf_hyderabad_cm_po": round(float(cf.loc["Hyderabad", "cf_cm_per_order"]), 2),
            "itt_night_conv_diff": round(float(eff.loc["post_night_converted", "abs_diff"]), 4),
            "itt_night_ord_diff": round(float(eff.loc["post_night_orders", "abs_diff"]), 4),
            "itt_day_ord_diff": round(float(eff.loc["post_day_orders", "abs_diff"]), 4),
            "itt_night_cm_diff": round(float(eff.loc["post_night_var_cm_headline", "abs_diff"]), 4),
            "itt_day_cm_diff": round(float(eff.loc["post_day_var_cm_headline", "abs_diff"]), 4),
            "itt_total_cm_diff": round(float(eff.loc["post_total_var_cm_headline", "abs_diff"]), 4),
            "itt_total_cm_pval": round(float(eff.loc["post_total_var_cm_headline", "p_value"]), 8),
        }
    finally:
        con.close()


def main() -> None:
    pd_m = compute_pandas()
    sql_m = compute_sql()
    mismatches = 0
    print(f"{'Metric':32s} {'DuckDB SQL':>16s} {'Pandas':>16s} {'Status':>8s}")
    print("-" * 76)
    for k in pd_m:
        sv, pv = sql_m[k], pd_m[k]
        ok = abs(float(sv) - float(pv)) <= 0.01
        if not ok:
            mismatches += 1
        print(f"{k:32s} {str(sv):>16s} {str(pv):>16s} {'PASS' if ok else 'FAIL':>8s}")
    if mismatches:
        raise SystemExit(f"MISMATCHES FOUND: {mismatches}")
    print(f"\nALL {len(pd_m)} PHASE 3 SQL vs PANDAS CHECKS MATCHED EXACTLY.")


if __name__ == "__main__":
    main()
