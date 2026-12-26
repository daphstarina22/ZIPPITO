"""Independent pandas recomputation of Phase 1 cleaning metrics vs DuckDB SQL.

Does NOT touch DuckDB cleaning tables for its calculations; reads data/raw/ directly
in pandas and asserts exact agreement with data/processed/zippto.duckdb.
"""

from __future__ import annotations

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


def compute_pandas_metrics() -> dict[str, int | float]:
    raw = pd.read_csv(RAW_DIR / "orders.csv", dtype=str, keep_default_na=False)
    stores = pd.read_csv(RAW_DIR / "stores.csv", dtype=str, keep_default_na=False)

    raw_rows = len(raw)
    exact_dups = int(raw.duplicated().sum())
    utc_rows = int(raw["created_at"].str.endswith("Z").sum())
    raw_test_rows = int((raw["is_test"].str.lower().str.strip() == "true").sum())

    # Convert timestamps to IST
    is_utc = (raw["source_system"] == "legacy_pos") | raw["created_at"].str.endswith("Z")
    ts_utc = pd.to_datetime(raw.loc[is_utc, "created_at"], utc=True).dt.tz_convert("Asia/Kolkata")
    ts_app = pd.to_datetime(raw.loc[~is_utc, "created_at"]).dt.tz_localize("Asia/Kolkata")
    raw["created_at_ist"] = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns, Asia/Kolkata]")
    raw.loc[is_utc, "created_at_ist"] = ts_utc
    raw.loc[~is_utc, "created_at_ist"] = ts_app

    # Naive raw hour for band flip count
    raw["raw_hour"] = pd.to_datetime(
        raw["created_at"].str.replace("Z", "", regex=False).str.replace("T", " ", regex=False)
    ).dt.hour
    raw["city_clean"] = raw["city"].str.strip().str.lower().map(CITY_MAP)
    raw["gmv_num"] = pd.to_numeric(raw["gmv"])
    raw["is_night"] = raw["created_at_ist"].dt.hour < 4
    raw["is_post_launch"] = raw["created_at_ist"] >= pd.Timestamp("2026-09-28 00:00:00", tz="Asia/Kolkata")
    raw["base_order_id"] = raw["order_id"].str.replace(r"-R$", "", regex=True)

    # Deduplicate by order_id
    raw["_src_rank"] = (raw["source_system"] != "app").astype(int)
    raw["_orig_idx"] = range(len(raw))
    dedup_all = raw.sort_values(["order_id", "_src_rank", "_orig_idx"]).drop_duplicates("order_id", keep="first")
    dup_removed = raw_rows - len(dedup_all)

    # Remove test orders
    valid = dedup_all[(dedup_all["is_test"].str.lower().str.strip() != "true") & (dedup_all["customer_id"] != "C_TEST_QA")].copy()
    test_removed_unique = len(dedup_all) - len(valid)

    deliv = valid[valid["status"] == "DELIVERED"].copy()
    canc = valid[valid["status"] == "CANCELLED"].copy()
    refs = valid[valid["status"] == "REFUNDED"].copy()

    # Check band flip on delivered
    band_flip_deliv = int(((deliv["raw_hour"] < 4) != deliv["is_night"]).sum())

    # Refund linkage
    ref_j = refs.merge(
        deliv[["order_id", "is_night", "is_post_launch", "gmv_num"]].rename(
            columns={"order_id": "base_order_id", "is_night": "orig_is_night", "is_post_launch": "orig_post", "gmv_num": "orig_gmv"}
        ),
        on="base_order_id",
        how="left",
    )
    refund_band_flips = int((ref_j["is_night"] != ref_j["orig_is_night"]).sum())
    refund_launch_flips = int((ref_j["is_post_launch"] != ref_j["orig_post"]).sum())
    total_deliv_gmv = round(float(deliv["gmv_num"].sum()), 2)
    total_refund_gmv = round(float(refs["gmv_num"].sum()), 2)
    total_net_gmv = round(total_deliv_gmv + total_refund_gmv, 2)

    post_night_stores = int((stores["night_enabled"].str.lower() == "true").sum())
    post_days = len(pd.date_range("2026-09-28", "2026-11-22", freq="D"))

    return {
        "raw_rows": raw_rows,
        "exact_dups": exact_dups,
        "dup_removed": dup_removed,
        "dedup_all": len(dedup_all),
        "utc_raw_rows": utc_rows,
        "raw_test_rows": raw_test_rows,
        "test_removed_unique": test_removed_unique,
        "clean_orders": len(valid),
        "clean_delivered": len(deliv),
        "clean_cancelled": len(canc),
        "clean_refunds": len(refs),
        "post_launch_delivered": int(deliv["is_post_launch"].sum()),
        "post_launch_night_delivered": int((deliv["is_post_launch"] & deliv["is_night"]).sum()),
        "post_launch_day_delivered": int((deliv["is_post_launch"] & ~deliv["is_night"]).sum()),
        "utc_band_flip_delivered": band_flip_deliv,
        "refund_band_flips": refund_band_flips,
        "refund_launch_flips": refund_launch_flips,
        "total_deliv_gmv": total_deliv_gmv,
        "total_refund_gmv": total_refund_gmv,
        "total_net_gmv": total_net_gmv,
        "store_nights_total": post_night_stores * post_days,
    }


def compute_sql_metrics() -> dict[str, int | float]:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        q = con.execute("""
            SELECT
                (SELECT COUNT(*) FROM raw_orders) AS raw_rows,
                (SELECT COUNT(*) - COUNT(DISTINCT (order_id, customer_id, store_id, rider_id, raw_city, raw_created_at, source_system, status, gmv, discount, delivery_fee, promo_code, promised_minutes, delivered_minutes, is_test)) FROM stg_orders_parsed) AS exact_dups,
                (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM clean_orders_all) AS dup_removed,
                (SELECT COUNT(*) FROM clean_orders_all) AS dedup_all,
                (SELECT COUNT(*) FROM stg_orders_parsed WHERE is_utc_timestamp) AS utc_raw_rows,
                (SELECT COUNT(*) FROM stg_orders_parsed WHERE is_test) AS raw_test_rows,
                (SELECT COUNT(*) FROM clean_orders_all WHERE is_test) AS test_removed_unique,
                (SELECT COUNT(*) FROM clean_orders) AS clean_orders,
                (SELECT COUNT(*) FROM clean_delivered_orders) AS clean_delivered,
                (SELECT COUNT(*) FROM clean_cancelled_orders) AS clean_cancelled,
                (SELECT COUNT(*) FROM clean_refunds) AS clean_refunds,
                (SELECT COUNT(*) FROM clean_delivered_orders WHERE is_post_launch) AS post_launch_delivered,
                (SELECT COUNT(*) FROM clean_delivered_orders WHERE is_post_launch AND is_night) AS post_launch_night_delivered,
                (SELECT COUNT(*) FROM clean_delivered_orders WHERE is_post_launch AND NOT is_night) AS post_launch_day_delivered,
                (SELECT COUNT(*) FROM clean_orders WHERE status = 'DELIVERED' AND raw_clock_is_night <> is_night) AS utc_band_flip_delivered,
                (SELECT COUNT(*) FROM clean_refunds WHERE refund_is_night <> orig_is_night) AS refund_band_flips,
                (SELECT COUNT(*) FROM clean_refunds WHERE refund_is_post_launch <> orig_is_post_launch) AS refund_launch_flips,
                (SELECT ROUND(SUM(gmv), 2) FROM clean_delivered_orders) AS total_deliv_gmv,
                (SELECT ROUND(SUM(refund_gmv), 2) FROM clean_delivered_orders) AS total_refund_gmv,
                (SELECT ROUND(SUM(net_gmv), 2) FROM clean_delivered_orders) AS total_net_gmv,
                (SELECT COUNT(*) FROM store_night_calendar) AS store_nights_total
        """).fetchdf().iloc[0].to_dict()
        return {k: (round(float(v), 2) if isinstance(v, float) else int(v)) for k, v in q.items()}
    finally:
        con.close()


def main() -> None:
    pd_m = compute_pandas_metrics()
    sql_m = compute_sql_metrics()
    mismatches = 0
    print(f"{'Metric':32s} {'DuckDB SQL':>16s} {'Pandas':>16s} {'Status':>8s}")
    print("-" * 76)
    for k in pd_m:
        sv, pv = sql_m[k], pd_m[k]
        ok = abs(float(sv) - float(pv)) < 0.01
        if not ok:
            mismatches += 1
        print(f"{k:32s} {str(sv):>16s} {str(pv):>16s} {'PASS' if ok else 'FAIL':>8s}")
    if mismatches:
        raise SystemExit(f"MISMATCHES FOUND: {mismatches}")
    print("\nALL 21 SQL vs PANDAS CHECKS MATCHED EXACTLY.")


if __name__ == "__main__":
    main()
