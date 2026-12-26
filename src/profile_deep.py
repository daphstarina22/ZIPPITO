"""Phase 1 deep verification probes for subtle traps in raw Zippto Night Owl data."""

from __future__ import annotations

from pathlib import Path
import pandas as pd

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"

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


def main() -> None:
    orders = pd.read_csv(RAW_DIR / "orders.csv", dtype=str, keep_default_na=False)
    customers = pd.read_csv(RAW_DIR / "customers.csv", dtype=str, keep_default_na=False)
    stores = pd.read_csv(RAW_DIR / "stores.csv", dtype=str, keep_default_na=False)
    riders = pd.read_csv(RAW_DIR / "riders.csv", dtype=str, keep_default_na=False)
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv", dtype=str, keep_default_na=False)

    orders["gmv_num"] = pd.to_numeric(orders["gmv"])
    orders["disc_num"] = pd.to_numeric(orders["discount"])
    orders["fee_num"] = pd.to_numeric(orders["delivery_fee"])
    orders["prom_num"] = pd.to_numeric(orders["promised_minutes"])
    orders["deliv_num"] = pd.to_numeric(orders["delivered_minutes"], errors="coerce")
    orders["city_clean"] = orders["city"].str.strip().str.lower().map(CITY_MAP)

    print("1. Unmapped city values:", int(orders["city_clean"].isna().sum()))
    print("   City mapping counts:\n", orders["city_clean"].value_counts().to_string())

    # Convert timestamps to IST
    is_utc = orders["source_system"] == "legacy_pos"
    # Verify ends_with_Z == legacy_pos strictly
    print("\n2. UTC check: ends_with_Z vs source_system==legacy_pos mismatches:",
          int((orders["created_at"].str.endswith("Z") != is_utc).sum()))
    ts_utc = pd.to_datetime(orders.loc[is_utc, "created_at"], utc=True)
    ts_app = pd.to_datetime(orders.loc[~is_utc, "created_at"]).dt.tz_localize("Asia/Kolkata")
    orders["created_at_ist"] = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns, Asia/Kolkata]")
    orders.loc[is_utc, "created_at_ist"] = ts_utc.dt.tz_convert("Asia/Kolkata")
    orders.loc[~is_utc, "created_at_ist"] = ts_app
    print("   Null IST timestamps:", int(orders["created_at_ist"].isna().sum()))

    # Compare app vs legacy_pos timestamps on duplicated order_ids
    dup = orders[orders.duplicated("order_id", keep=False)].copy()
    print("\n3. Duplicates breakdown by status & is_test (distinct order_ids):")
    print(dup.drop_duplicates("order_id").groupby(["status", "is_test"]).size().to_string())
    print("   Duplicates breakdown by status & is_test (excess rows):")
    print(dup.groupby(["status", "is_test"]).size().sub(dup.drop_duplicates("order_id").groupby(["status", "is_test"]).size()).to_string())

    # Check exact timestamp match AFTER IST conversion for ALL dup order_ids
    ts_diff_oids = dup.groupby("order_id")["created_at_ist"].nunique()
    print("   Dup order_ids with DIFFERENT created_at_ist:", int((ts_diff_oids > 1).sum()))
    city_diff_oids = dup.groupby("order_id")["city_clean"].nunique()
    print("   Dup order_ids with DIFFERENT city_clean:", int((city_diff_oids > 1).sum()))
    other_cols = [c for c in ["customer_id", "store_id", "rider_id", "status", "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes", "is_test"] if dup.groupby("order_id")[c].nunique().gt(1).any()]
    print("   Other cols differing within dup order_ids:", other_cols)

    # Check test orders breakdown
    test = orders[orders["is_test"] == "True"]
    print("\n4. Test orders breakdown:")
    print(test.groupby(["status", "source_system"]).size().to_string())
    print("   Test order_id prefix counts:", test["order_id"].str[:2].value_counts().to_dict())
    print("   Non-test with customer_id C_TEST_QA:", int(((orders["is_test"] == "False") & (orders["customer_id"] == "C_TEST_QA")).sum()))
    print("   Non-test with order_id starting with T:", int(((orders["is_test"] == "False") & (orders["order_id"].str.startswith("T"))).sum()))

    # Check delivered_minutes vs status
    print("\n5. Null delivered_minutes by status:")
    print(orders.assign(deliv_null=orders["deliv_num"].isna()).groupby(["status", "deliv_null"]).size().to_string())

    # Deduplicated orders (non-test)
    dedup = orders.sort_values(["order_id", "source_system"]).drop_duplicates("order_id", keep="first").copy()
    dedup_valid = dedup[dedup["is_test"] == "False"].copy()
    print(f"\n6. After dedup all rows: {len(dedup)} (removed {len(orders) - len(dedup)})")
    print("   Status counts (after dedup, incl test):")
    print(dedup.groupby(["status", "is_test"]).size().to_string())

    # City consistency across dimensions (excluding test)
    m_c = dedup_valid.merge(customers[["customer_id", "city"]].rename(columns={"city": "cust_city"}), on="customer_id", how="left")
    m_c = m_c.merge(stores[["store_id", "city", "night_enabled"]].rename(columns={"city": "store_city"}), on="store_id", how="left")
    m_c = m_c.merge(riders[["rider_id", "city"]].rename(columns={"city": "rider_city"}), on="rider_id", how="left")
    print("\n7. City mismatch vs dimensions (non-test dedup):")
    print("   order vs customer:", int((m_c["city_clean"] != m_c["cust_city"]).sum()))
    print("   order vs store   :", int((m_c["city_clean"] != m_c["store_city"]).sum()))
    print("   order vs rider   :", int((m_c["city_clean"] != m_c["rider_city"]).sum()))

    # Date range & night orders before launch
    deliv = m_c[m_c["status"] == "DELIVERED"].copy()
    deliv["hour_ist"] = deliv["created_at_ist"].dt.hour
    launch = pd.Timestamp("2026-09-28 00:00:00", tz="Asia/Kolkata")
    deliv["is_night"] = deliv["hour_ist"] < 4
    deliv["post_launch"] = deliv["created_at_ist"] >= launch
    print("\n8. Date range (IST, delivered non-test):")
    print("   min:", deliv["created_at_ist"].min(), "max:", deliv["created_at_ist"].max())
    print("   Night vs post_launch:")
    print(pd.crosstab(deliv["post_launch"], deliv["is_night"], margins=True).to_string())
    print("   Post-launch night by store night_enabled:")
    print(deliv[deliv["post_launch"] & deliv["is_night"]]["night_enabled"].value_counts().to_string())
    print("   Post-launch day by store night_enabled:")
    print(deliv[deliv["post_launch"] & ~deliv["is_night"]]["night_enabled"].value_counts().to_string())

    # Also check raw UTC misinterpretation count (orders shifting day/night band due to UTC->IST)
    deliv["hour_raw"] = pd.to_datetime(deliv["created_at"].str.replace("Z", "", regex=False).str.replace("T", " ", regex=False)).dt.hour
    deliv["is_night_raw"] = deliv["hour_raw"] < 4
    shifted = (deliv["is_night"] != deliv["is_night_raw"]).sum()
    print(f"   Delivered orders whose day/night band flips if UTC is not converted: {int(shifted)}")

    # Check if UTC rows appear in BOTH pre-launch and post-launch
    print("   source_system counts for delivered orders (post_launch x is_night):")
    print(pd.crosstab([deliv["post_launch"], deliv["is_night"]], deliv["source_system"]).to_string())

    # Refunds vs original order analysis
    refs = dedup_valid[dedup_valid["status"] == "REFUNDED"].copy()
    refs["base_order_id"] = refs["order_id"].str.replace(r"-R$", "", regex=True)
    orig_cols = deliv[["order_id", "created_at_ist", "hour_ist", "is_night", "post_launch", "gmv_num", "discount", "delivery_fee", "store_id", "city_clean"]].rename(
        columns=lambda c: f"orig_{c}" if c != "order_id" else "base_order_id"
    )
    refs_j = refs.merge(orig_cols, on="base_order_id", how="left")
    refs_j["ref_hour_ist"] = refs_j["created_at_ist"].dt.hour
    refs_j["ref_is_night"] = refs_j["ref_hour_ist"] < 4
    refs_j["lag_hours"] = (refs_j["created_at_ist"] - refs_j["orig_created_at_ist"]).dt.total_seconds() / 3600.0
    refs_j["refund_ratio"] = (-refs_j["gmv_num"]) / refs_j["orig_gmv_num"]
    print("\n9. Refunds vs original orders:")
    print(f"   Unique refund rows: {len(refs_j)}, unmatched: {int(refs_j['orig_gmv_num'].isna().sum())}")
    print(f"   Refunds where refund timestamp band != original order band: {int((refs_j['ref_is_night'] != refs_j['orig_is_night']).sum())}")
    print(f"   Refunds where refund post_launch != original post_launch: {int(((refs_j['created_at_ist'] >= launch) != refs_j['orig_post_launch']).sum())}")
    print(f"   Lag hours: min={refs_j['lag_hours'].min():.2f}, med={refs_j['lag_hours'].median():.2f}, max={refs_j['lag_hours'].max():.2f}")
    print(f"   Refund ratio (-ref_gmv / orig_gmv): min={refs_j['refund_ratio'].min():.4f}, med={refs_j['refund_ratio'].median():.4f}, max={refs_j['refund_ratio'].max():.4f}")
    print(f"   Full refunds (ratio >= 0.999): {int((refs_j['refund_ratio'] >= 0.999).sum())}, partial: {int((refs_j['refund_ratio'] < 0.999).sum())}")
    print("   Refund discount/fee nonzero:", int((refs_j["disc_num"] != 0).sum()), int((refs_j["fee_num"] != 0).sum()))
    print("   Refunds per original order max:", int(refs_j.groupby("base_order_id").size().max()))

    # Preview delivery_fee vs experiment_group & day/night (to flag any data anomaly early)
    deliv_e = deliv.merge(exp, on="customer_id", how="left")
    print("\n10. Delivery fee vs experiment_group (post_launch):")
    print(pd.crosstab([deliv_e.loc[deliv_e["post_launch"], "is_night"], deliv_e.loc[deliv_e["post_launch"], "experiment_group"]],
                      deliv_e.loc[deliv_e["post_launch"], "fee_num"]).to_string())
    print("    Delivery fee pre_launch:")
    print(deliv_e.loc[~deliv_e["post_launch"], "fee_num"].value_counts().to_string())
    print("    Promo code vs (post_launch, is_night):")
    print(pd.crosstab([deliv_e["post_launch"], deliv_e["is_night"]], deliv_e["promo_code"]).to_string())
    print("    Night stores distinct count in post-launch night orders:", deliv.loc[deliv["post_launch"] & deliv["is_night"], "store_id"].nunique())
    # Count store-nights with 0 orders
    post_dates = pd.date_range("2026-09-28", deliv["created_at_ist"].max().date(), freq="D")
    night_stores = stores.loc[stores["night_enabled"] == "True", "store_id"].tolist()
    all_sn = len(post_dates) * len(night_stores)
    active_sn = deliv.loc[deliv["post_launch"] & deliv["is_night"]].assign(d=lambda x: x["created_at_ist"].dt.date).groupby(["store_id", "d"]).ngroups
    print(f"    Post-launch days: {len(post_dates)} ({post_dates.min().date()} to {post_dates.max().date()})")
    print(f"    Night-enabled stores: {len(night_stores)}, total store-nights: {all_sn}, active store-nights: {active_sn}, zero-order store-nights: {all_sn - active_sn}")
    print("    Any non-DELIVERED promo/fee anomalies or duplicate test orders:")
    print("    Raw row count check:", len(orders), "==", len(dedup), "+", len(orders) - len(dedup))

    # Check Week numbering boundaries
    min_date = deliv["created_at_ist"].min().date()
    max_date = deliv["created_at_ist"].max().date()
    print(f"\n11. Date boundaries: min={min_date} ({pd.Timestamp(min_date).day_name()}), max={max_date} ({pd.Timestamp(max_date).day_name()}), total_days={(max_date - min_date).days + 1}")
    # Check 2026-09-28 day of week and weeks since launch
    print(f"    Launch 2026-09-28 is {pd.Timestamp('2026-09-28').day_name()}, day offset from 2026-08-03 = {(pd.Timestamp('2026-09-28') - pd.Timestamp('2026-08-03')).days} days = {(pd.Timestamp('2026-09-28') - pd.Timestamp('2026-08-03')).days // 7} full weeks (Week 9!)")
    print("    Any orders with created_at_ist < 2026-08-03:", int((deliv["created_at_ist"] < pd.Timestamp("2026-08-03", tz="Asia/Kolkata")).sum()))
    print("    Any orders with created_at_ist >= 2026-11-23:", int((deliv["created_at_ist"] >= pd.Timestamp("2026-11-23", tz="Asia/Kolkata")).sum()))
    print("    Check exact count of raw rows with created_at_ist >= 2026-09-28:", int((orders["created_at_ist"] >= launch).sum()))
    print("    Check refund rows min/max:", refs["created_at_ist"].min(), refs["created_at_ist"].max())


if __name__ == "__main__":
    main()
