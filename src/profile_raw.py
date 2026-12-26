"""Phase 1: Deep profiling of all raw Zippto Night Owl files."""

from __future__ import annotations

import json
from pathlib import Path
import pandas as pd

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"


def main() -> None:
    print("=" * 80)
    print("COST SHEET & RIDER COST")
    print("=" * 80)
    with open(RAW_DIR / "cost_sheet.json", encoding="utf-8") as f:
        print(json.dumps(json.load(f), indent=2))
    rider_cost = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    print(f"cost_rider_by_hour rows={len(rider_cost)}, hours={rider_cost['hour'].min()}..{rider_cost['hour'].max()}, nulls={rider_cost.isna().sum().to_dict()}")

    print("\n" + "=" * 80)
    print("DIMENSIONS")
    print("=" * 80)
    customers = pd.read_csv(RAW_DIR / "customers.csv", dtype=str, keep_default_na=False)
    stores = pd.read_csv(RAW_DIR / "stores.csv", dtype=str, keep_default_na=False)
    riders = pd.read_csv(RAW_DIR / "riders.csv", dtype=str, keep_default_na=False)
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv", dtype=str, keep_default_na=False)

    for name, df in [("customers", customers), ("stores", stores), ("riders", riders), ("experiment_assignment", exp)]:
        print(f"\n--- {name}: shape={df.shape} ---")
        print("columns:", list(df.columns))
        print("head:\n", df.head(5).to_string(index=False))
        print("empty strings per col:", {c: int((df[c].str.strip() == "").sum()) for c in df.columns})
        print("exact dup rows:", int(df.duplicated().sum()))
        pk = df.columns[0]
        print(f"unique {pk}: {df[pk].nunique()} (dups={len(df) - df[pk].nunique()})")
        if "city" in df.columns:
            print("city values:", df["city"].value_counts().to_dict())

    print("\n--- experiment_assignment checks ---")
    for col in exp.columns[1:]:
        print(f"  {col}: {exp[col].value_counts().to_dict()}")
    cust_ids = set(customers["customer_id"])
    exp_ids = set(exp["customer_id"])
    print(f"customers - exp: {len(cust_ids - exp_ids)}, exp - customers: {len(exp_ids - cust_ids)}")

    print("\n--- stores checks ---")
    print("night_enabled values:", stores["night_enabled"].value_counts().to_dict())
    print("stores by city & night_enabled:\n", stores.groupby(["city", "night_enabled"]).size().to_string())

    print("\n" + "=" * 80)
    print("ORDERS.CSV RAW PROFILE")
    print("=" * 80)
    orders = pd.read_csv(RAW_DIR / "orders.csv", dtype=str, keep_default_na=False)
    print(f"shape={orders.shape}")
    print("columns:", list(orders.columns))
    print("\nhead(10):\n", orders.head(10).to_string(index=False))
    print("\nempty strings / NA-like per col:")
    for c in orders.columns:
        empties = int((orders[c].str.strip() == "").sum())
        na_like = int(orders[c].str.strip().str.lower().isin(["null", "none", "nan", "na", "n/a"]).sum())
        print(f"  {c:20s}: empty={empties:6d}, na_like={na_like:6d}, nunique={orders[c].nunique()}")

    print("\nexact duplicate rows:", int(orders.duplicated().sum()))
    print("unique order_id:", orders["order_id"].nunique())
    print("duplicate order_id excess rows:", len(orders) - orders["order_id"].nunique())

    print("\nsource_system values:")
    print(orders["source_system"].value_counts(dropna=False).to_string())

    print("\nstatus values:")
    print(orders["status"].value_counts(dropna=False).to_string())

    print("\ncity raw values (repr to expose spaces/case):")
    for val, cnt in orders["city"].value_counts().items():
        print(f"  {val!r:25s}: {cnt}")

    # Check timestamp patterns by source_system
    print("\n--- Timestamp pattern checks ---")
    ts_col = [c for c in orders.columns if "time" in c.lower() or "ts" in c.lower() or "date" in c.lower() or "created" in c.lower()]
    print("timestamp-like columns:", ts_col)
    for tc in ts_col:
        has_z = orders[tc].str.endswith("Z")
        has_plus = orders[tc].str.contains(r"\+\d{2}:?\d{2}$", regex=True)
        has_t = orders[tc].str.contains("T", regex=False)
        print(f"\nColumn {tc}: ends_with_Z={int(has_z.sum())}, has_offset={int(has_plus.sum())}, has_T={int(has_t.sum())}")
        print(orders.assign(ends_Z=has_z, has_offset=has_plus, has_T=has_t)
              .groupby(["source_system", "ends_Z", "has_offset", "has_T"]).size().to_string())
        print("sample by source_system:")
        for ss, grp in orders.groupby("source_system"):
            print(f"  {ss!r}: {grp[tc].head(5).tolist()}")

    # Identify order_id patterns (refunds, test, etc.)
    print("\n--- order_id patterns ---")
    is_r_suffix = orders["order_id"].str.endswith("-R")
    print("ends with -R:", int(is_r_suffix.sum()))
    print("status vs ends_with_-R:\n", pd.crosstab(orders["status"], is_r_suffix))
    print("sample -R rows:\n", orders[is_r_suffix].head(5).to_string(index=False))

    # Check non-standard order_id prefixes/suffixes
    oid_pattern = orders["order_id"].str.extract(r"^([A-Za-z_-]+)\d+(.*)$")
    print("order_id prefix/suffix patterns:\n", oid_pattern.value_counts().head(20).to_string())

    # Check test orders across columns
    print("\n--- Test order detection across columns ---")
    for c in ["order_id", "customer_id", "store_id", "rider_id", "promo_code", "status", "source_system", "city"]:
        if c in orders.columns:
            m = orders[c].str.contains("test|demo|qa|dummy|sandbox|debug", case=False, regex=True)
            if m.any():
                print(f"  {c} matches 'test/demo/qa/dummy': {int(m.sum())} rows, sample={orders.loc[m, c].unique()[:10].tolist()}")
    for c in orders.columns:
        if "test" in c.lower() or "flag" in c.lower():
            print(f"  flag column {c}: {orders[c].value_counts().to_dict()}")

    # Check promo codes
    if "promo_code" in orders.columns:
        print("\npromo_code values:")
        print(orders["promo_code"].value_counts().to_string())

    # Check payment/other categorical cols
    for c in orders.columns:
        if c not in ts_col and c not in ["order_id", "customer_id", "rider_id", "store_id", "city", "source_system", "status", "promo_code"]:
            if orders[c].nunique() <= 30:
                print(f"\n{c} values:\n", orders[c].value_counts().to_string())

    # Check numeric columns
    print("\n--- Numeric column stats ---")
    num_candidates = ["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes", "items", "item_count", "order_value", "refund_amount"]
    for c in orders.columns:
        if c in num_candidates or any(k in c.lower() for k in ["gmv", "disc", "fee", "min", "amt", "amount", "qty", "item", "price", "val"]):
            s = pd.to_numeric(orders[c], errors="coerce")
            bad = int(s.isna().sum() - (orders[c].str.strip() == "").sum())
            print(f"  {c:20s}: non_numeric={bad}, null_or_empty={int(s.isna().sum())}, min={s.min()}, p5={s.quantile(0.05)}, med={s.median()}, p95={s.quantile(0.95)}, max={s.max()}, neg={int((s < 0).sum())}, zero={int((s == 0).sum())}")

    # Check referential integrity
    print("\n--- Referential integrity ---")
    o_cust = set(orders["customer_id"])
    o_store = set(orders["store_id"])
    o_rider = set(orders["rider_id"])
    print("order customer_ids NOT in customers.csv:", len(o_cust - cust_ids), sorted(list(o_cust - cust_ids))[:15])
    print("rows with unknown customer_id:", int((~orders["customer_id"].isin(cust_ids)).sum()))
    print("order store_ids NOT in stores.csv:", len(o_store - set(stores["store_id"])), sorted(list(o_store - set(stores["store_id"])))[:15])
    print("rows with unknown store_id:", int((~orders["store_id"].isin(stores["store_id"])).sum()))
    print("order rider_ids NOT in riders.csv:", len(o_rider - set(riders["rider_id"])), sorted(list(o_rider - set(riders["rider_id"])))[:15])
    print("rows with unknown rider_id:", int((~orders["rider_id"].isin(riders["rider_id"])).sum()))

    # Deep dive into duplicate order_ids
    print("\n--- Duplicate order_id deep dive ---")
    dup_oids = orders[orders.duplicated("order_id", keep=False)].sort_values("order_id")
    print(f"rows sharing a duplicated order_id: {len(dup_oids)}, distinct order_ids duplicated: {dup_oids['order_id'].nunique()}")
    if len(dup_oids) > 0:
        print("duplication count distribution:")
        print(dup_oids.groupby("order_id").size().value_counts().sort_index().to_string())
        print("sample duplicated order_ids (first 12 rows):")
        print(dup_oids.head(12).to_string(index=False))
        print("source_system combos for duplicated order_ids:")
        ss_combos = dup_oids.groupby("order_id")["source_system"].apply(lambda s: "+".join(sorted(s)))
        print(ss_combos.value_counts().to_string())
        exact_vs_inexact = dup_oids.groupby("order_id").apply(lambda g: g.duplicated().any(), include_groups=False)
        print("dup order_ids with at least one exact dup row:", int(exact_vs_inexact.sum()),
              "without exact dup row:", int((~exact_vs_inexact).sum()))
        # Check which columns differ among duplicated order_ids
        def diff_cols(g: pd.DataFrame) -> list[str]:
            return [c for c in g.columns if g[c].nunique() > 1]
        from collections import Counter
        col_diffs = Counter()
        for _, g in dup_oids.groupby("order_id"):
            for c in g.columns:
                if g[c].nunique() > 1:
                    col_diffs[c] += 1
        print("columns differing within duplicate order_ids:", dict(col_diffs))

    # Check if refunds link to original orders
    print("\n--- Refund linkage check ---")
    refunds = orders[is_r_suffix | (orders["status"].str.upper() == "REFUNDED")].copy()
    print(f"refund-like rows (ends -R OR status=REFUNDED): {len(refunds)}")
    print("refund unique order_id:", refunds["order_id"].nunique())
    refunds["base_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
    non_ref_ids = set(orders.loc[~(is_r_suffix | (orders["status"].str.upper() == "REFUNDED")), "order_id"])
    print("refund base_order_ids matching a non-refund row:", int(refunds["base_order_id"].isin(non_ref_ids).sum()))
    print("refund base_order_ids NOT matching any non-refund row:", int((~refunds["base_order_id"].isin(non_ref_ids)).sum()))
    # Check status of matched original orders
    orig_status = orders.loc[~(is_r_suffix | (orders["status"].str.upper() == "REFUNDED"))].drop_duplicates("order_id").set_index("order_id")["status"]
    matched_statuses = refunds["base_order_id"].map(orig_status).value_counts(dropna=False)
    print("status of original order for refunds:\n", matched_statuses.to_string())
    # Check duplicate refund rows
    print("duplicate refund order_ids:", len(refunds) - refunds["order_id"].nunique())


if __name__ == "__main__":
    main()
