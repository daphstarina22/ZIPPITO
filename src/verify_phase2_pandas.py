"""Independent pandas recomputation of Phase 2 (M2 unit economics & M3 12 questions) vs DuckDB SQL."""

from __future__ import annotations

import json
from pathlib import Path
import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
DB_PATH = ROOT / "data" / "processed" / "zippto.duckdb"

CITY_MAP = {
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


def compute_pandas() -> dict[str, float]:
    raw = pd.read_csv(RAW_DIR / "orders.csv", dtype=str, keep_default_na=False)
    stores = pd.read_csv(RAW_DIR / "stores.csv", dtype=str, keep_default_na=False)
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv", dtype=str, keep_default_na=False)
    rcost = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    with open(RAW_DIR / "cost_sheet.json", encoding="utf-8") as f:
        cs = json.load(f)

    gm_rate = float(cs["gross_margin_on_goods"])
    pkg = float(cs["packaging_cost_per_order"])
    sn_cost = float(cs["night_store_cost_per_store_per_night_inr"])

    q11_utc_raw = int(raw["created_at"].str.endswith("Z").sum())

    is_utc = (raw["source_system"] == "legacy_pos") | raw["created_at"].str.endswith("Z")
    ts_ist = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns, Asia/Kolkata]")
    ts_ist.loc[is_utc] = pd.to_datetime(raw.loc[is_utc, "created_at"], utc=True).dt.tz_convert("Asia/Kolkata")
    ts_ist.loc[~is_utc] = pd.to_datetime(raw.loc[~is_utc, "created_at"]).dt.tz_localize("Asia/Kolkata")
    raw["created_at_ist"] = ts_ist
    raw["date_ist"] = raw["created_at_ist"].dt.date
    raw["hour_ist"] = raw["created_at_ist"].dt.hour
    raw["is_night"] = raw["hour_ist"] < 4
    raw["is_post"] = raw["created_at_ist"] >= pd.Timestamp("2026-09-28 00:00:00", tz="Asia/Kolkata")
    raw["city_c"] = raw["city"].str.strip().str.lower().map(CITY_MAP)
    raw["base_id"] = raw["order_id"].str.replace(r"-R$", "", regex=True)
    raw["gmv_n"] = pd.to_numeric(raw["gmv"])
    raw["disc_n"] = pd.to_numeric(raw["discount"])
    raw["fee_n"] = pd.to_numeric(raw["delivery_fee"])
    raw["prom_n"] = pd.to_numeric(raw["promised_minutes"])
    raw["deliv_n"] = pd.to_numeric(raw["delivered_minutes"], errors="coerce")

    raw["_sr"] = (raw["source_system"] != "app").astype(int)
    raw["_i"] = range(len(raw))
    dedup = raw.sort_values(["order_id", "_sr", "_i"]).drop_duplicates("order_id", keep="first")
    q10_dup = len(raw) - len(dedup)

    valid = dedup[(dedup["is_test"].str.lower() != "true") & (dedup["customer_id"] != "C_TEST_QA")].copy()
    refs = valid[valid["status"] == "REFUNDED"][["base_id", "gmv_n"]].rename(
        columns={"base_id": "order_id", "gmv_n": "ref_gmv"}
    )
    deliv = valid[valid["status"] == "DELIVERED"].merge(refs, on="order_id", how="left")
    deliv["ref_gmv"] = deliv["ref_gmv"].fillna(0.0)
    deliv["net_gmv"] = deliv["gmv_n"] + deliv["ref_gmv"]
    deliv = deliv.merge(exp[["customer_id", "experiment_group"]], on="customer_id", how="left")
    deliv = deliv.merge(rcost.rename(columns={"hour": "hour_ist"}), on="hour_ist", how="left")
    deliv["is_on_time"] = deliv["deliv_n"] <= deliv["prom_n"]

    post = deliv[deliv["is_post"]].copy()
    night = post[post["is_night"]].copy()
    day = post[~post["is_night"]].copy()

    # Store-night calendar
    n_stores = int((stores["night_enabled"].str.lower() == "true").sum())
    n_days = len(pd.date_range("2026-09-28", "2026-11-22", freq="D"))
    total_sn_cost = n_stores * n_days * sn_cost

    def band_cm(df: pd.DataFrame, fixed_cost: float):
        net_rev = gm_rate * (df["gmv_n"] - df["disc_n"]) + df["fee_n"]
        net_rev_22 = gm_rate * (df["gmv_n"] + df["ref_gmv"] - df["disc_n"]) + df["fee_n"]
        net_rev_100 = net_rev + df["ref_gmv"]
        costs = df["rider_cost_per_order"] + pkg
        return (
            float((net_rev - costs).sum() - fixed_cost),
            float((net_rev_22 - costs).sum() - fixed_cost),
            float((net_rev_100 - costs).sum() - fixed_cost),
            float(net_rev.sum()),
        )

    n_cm, n_cm22, n_cm100, n_netrev = band_cm(night, total_sn_cost)
    d_cm, d_cm22, d_cm100, d_netrev = band_cm(day, 0.0)

    # Worst city night CM/order
    city_sn_cost = 4 * n_days * sn_cost
    city_night_cm = {}
    for c, g in night.groupby("city_c"):
        cm_c, _, _, _ = band_cm(g, city_sn_cost)
        city_night_cm[c] = cm_c / len(g)
    worst_city_cm = min(city_night_cm.values())

    # Night repeat rate
    cn = night.groupby("customer_id").size()
    repeat_pct = 100.0 * float((cn >= 2).sum()) / len(cn)

    # Q12 experiment
    eu = exp.merge(night.groupby("customer_id").size().rename("n_ord"), on="customer_id", how="left")
    eu["n_ord"] = eu["n_ord"].fillna(0)
    ctrl_rate = float(eu.loc[eu["experiment_group"] == "control", "n_ord"].mean())
    trt_rate = float(eu.loc[eu["experiment_group"] == "free_delivery", "n_ord"].mean())
    lift_pct = 100.0 * (trt_rate / ctrl_rate - 1.0)

    # Night CM split by exp group (pro-rata store cost)
    sn_cnt = night.groupby(["store_id", "date_ist"]).size().rename("sn_orders")
    night_sc = night.merge(sn_cnt, on=["store_id", "date_ist"], how="left")
    night_sc["sc_alloc"] = sn_cost / night_sc["sn_orders"]
    night_sc["cm_h"] = (
        gm_rate * (night_sc["gmv_n"] - night_sc["disc_n"]) + night_sc["fee_n"]
        - night_sc["rider_cost_per_order"] - pkg - night_sc["sc_alloc"]
    )
    ctrl_cm_po = float(night_sc.loc[night_sc["experiment_group"] == "control", "cm_h"].mean())
    trt_cm_po = float(night_sc.loc[night_sc["experiment_group"] == "free_delivery", "cm_h"].mean())

    return {
        "q01_delivered_orders": len(deliv),
        "q02_net_gmv_bengaluru": round(float(post.loc[post["city_c"] == "Bengaluru", "net_gmv"].sum()), 2),
        "q02_net_gmv_mumbai": round(float(post.loc[post["city_c"] == "Mumbai", "net_gmv"].sum()), 2),
        "q02_net_gmv_gurugram": round(float(post.loc[post["city_c"] == "Gurugram", "net_gmv"].sum()), 2),
        "q02_net_gmv_hyderabad": round(float(post.loc[post["city_c"] == "Hyderabad", "net_gmv"].sum()), 2),
        "q03_night_share_pct": round(100.0 * len(night) / len(post), 2),
        "q04_night_aov": round(float(night["gmv_n"].mean()), 2),
        "q04_day_aov": round(float(day["gmv_n"].mean()), 2),
        "q05_night_ontime_pct": round(100.0 * float(night["is_on_time"].mean()), 2),
        "q05_day_ontime_pct": round(100.0 * float(day["is_on_time"].mean()), 2),
        "q06_night_cm_headline_po": round(n_cm / len(night), 2),
        "q06_night_cm_sens22_po": round(n_cm22 / len(night), 2),
        "q06_night_cm_sens100_po": round(n_cm100 / len(night), 2),
        "q06_day_cm_headline_po": round(d_cm / len(day), 2),
        "q06_day_cm_sens22_po": round(d_cm22 / len(day), 2),
        "q06_day_cm_sens100_po": round(d_cm100 / len(day), 2),
        "q07_worst_city_night_cm_po": round(worst_city_cm, 2),
        "q08_night_repeat_pct": round(repeat_pct, 2),
        "q09_night_refund_gmv_pct": round(100.0 * (-float(night["ref_gmv"].sum())) / float(night["gmv_n"].sum()), 2),
        "q09_day_refund_gmv_pct": round(100.0 * (-float(day["ref_gmv"].sum())) / float(day["gmv_n"].sum()), 2),
        "q10_dup_rows_removed": q10_dup,
        "q11_utc_raw_rows": q11_utc_raw,
        "q12_control_night_opu": round(ctrl_rate, 4),
        "q12_free_deliv_night_opu": round(trt_rate, 4),
        "q12_lift_pct": round(lift_pct, 2),
        "night_net_revenue_total": round(n_netrev, 2),
        "day_net_revenue_total": round(d_netrev, 2),
        "night_total_store_cost": round(total_sn_cost, 2),
        "night_cm_control_po": round(ctrl_cm_po, 2),
        "night_cm_free_deliv_po": round(trt_cm_po, 2),
    }


def compute_sql() -> dict[str, float]:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        city_gmv = dict(con.execute("SELECT city, net_gmv FROM q02_net_gmv_by_city").fetchall())
        q6 = con.execute("SELECT day_night_band, cm_headline_per_order, cm_sens_22_per_order, cm_sens_100_per_order FROM q06_cm_per_order").df().set_index("day_night_band")
        q4 = con.execute("SELECT day_night_band, aov_gmv FROM q04_aov_night_day").df().set_index("day_night_band")
        q5 = con.execute("SELECT day_night_band, on_time_pct FROM q05_ontime_pct").df().set_index("day_night_band")
        q9 = con.execute("SELECT day_night_band, refund_rate_gmv_pct FROM q09_refund_rate").df().set_index("day_night_band")
        q12 = con.execute("SELECT experiment_group, night_orders_per_user, lift_pct FROM q12_exp_night_orders_per_user").df().set_index("experiment_group")
        wf = con.execute("SELECT day_night_band, net_revenue_headline, night_store_cost FROM ue_waterfall_day_vs_night").df().set_index("day_night_band")
        ne = con.execute("SELECT experiment_group, cm_headline_per_order FROM ue_night_by_experiment_group").df().set_index("experiment_group")
        return {
            "q01_delivered_orders": int(con.execute("SELECT delivered_orders FROM q01_delivered_orders").fetchone()[0]),
            "q02_net_gmv_bengaluru": round(float(city_gmv["Bengaluru"]), 2),
            "q02_net_gmv_mumbai": round(float(city_gmv["Mumbai"]), 2),
            "q02_net_gmv_gurugram": round(float(city_gmv["Gurugram"]), 2),
            "q02_net_gmv_hyderabad": round(float(city_gmv["Hyderabad"]), 2),
            "q03_night_share_pct": round(float(con.execute("SELECT night_share_pct FROM q03_night_share").fetchone()[0]), 2),
            "q04_night_aov": round(float(q4.loc["night", "aov_gmv"]), 2),
            "q04_day_aov": round(float(q4.loc["day", "aov_gmv"]), 2),
            "q05_night_ontime_pct": round(float(q5.loc["night", "on_time_pct"]), 2),
            "q05_day_ontime_pct": round(float(q5.loc["day", "on_time_pct"]), 2),
            "q06_night_cm_headline_po": round(float(q6.loc["night", "cm_headline_per_order"]), 2),
            "q06_night_cm_sens22_po": round(float(q6.loc["night", "cm_sens_22_per_order"]), 2),
            "q06_night_cm_sens100_po": round(float(q6.loc["night", "cm_sens_100_per_order"]), 2),
            "q06_day_cm_headline_po": round(float(q6.loc["day", "cm_headline_per_order"]), 2),
            "q06_day_cm_sens22_po": round(float(q6.loc["day", "cm_sens_22_per_order"]), 2),
            "q06_day_cm_sens100_po": round(float(q6.loc["day", "cm_sens_100_per_order"]), 2),
            "q07_worst_city_night_cm_po": round(float(con.execute("SELECT cm_headline_per_order FROM q07_worst_city_night_cm LIMIT 1").fetchone()[0]), 2),
            "q08_night_repeat_pct": round(float(con.execute("SELECT repeat_rate_pct FROM q08_night_repeat_rate").fetchone()[0]), 2),
            "q09_night_refund_gmv_pct": round(float(q9.loc["night", "refund_rate_gmv_pct"]), 2),
            "q09_day_refund_gmv_pct": round(float(q9.loc["day", "refund_rate_gmv_pct"]), 2),
            "q10_dup_rows_removed": int(con.execute("SELECT duplicate_rows_removed FROM q10_duplicate_rows_removed").fetchone()[0]),
            "q11_utc_raw_rows": int(con.execute("SELECT raw_utc_rows FROM q11_utc_raw_rows").fetchone()[0]),
            "q12_control_night_opu": round(float(q12.loc["control", "night_orders_per_user"]), 4),
            "q12_free_deliv_night_opu": round(float(q12.loc["free_delivery", "night_orders_per_user"]), 4),
            "q12_lift_pct": round(float(q12.loc["control", "lift_pct"]), 2),
            "night_net_revenue_total": round(float(wf.loc["night", "net_revenue_headline"]), 2),
            "day_net_revenue_total": round(float(wf.loc["day", "net_revenue_headline"]), 2),
            "night_total_store_cost": round(float(wf.loc["night", "night_store_cost"]), 2),
            "night_cm_control_po": round(float(ne.loc["control", "cm_headline_per_order"]), 2),
            "night_cm_free_deliv_po": round(float(ne.loc["free_delivery", "cm_headline_per_order"]), 2),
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
    print(f"\nALL {len(pd_m)} PHASE 2 SQL vs PANDAS CHECKS MATCHED EXACTLY.")


if __name__ == "__main__":
    main()
