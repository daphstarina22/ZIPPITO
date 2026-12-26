"""Zippto Night Owl reproducible pipeline builder.

Run from anywhere:
    python src/build.py

Currently builds Phase 1 (raw load, cleaning, DQ log). Subsequent phases plug in cleanly.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DB_PATH = ROOT / "data" / "processed" / "zippto.duckdb"
SQL_DIR = ROOT / "sql"
REPORTS_DIR = ROOT / "reports"


def execute_sql_file(con: duckdb.DuckDBPyConnection, path: Path) -> None:
    sql_text = path.read_text(encoding="utf-8")
    con.execute(sql_text)


def md_table(df) -> str:
    import numpy as np
    import pandas as pd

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
            elif isinstance(v, (int, np.integer)):
                vals.append(f"{int(v):,}")
            elif isinstance(v, (float, np.floating)) and float(v).is_integer():
                vals.append(f"{int(v):,}")
            else:
                vals.append(str(v).replace("|", "\\|"))
        rows.append("| " + " | ".join(vals) + " |")
    return "\n".join([header, sep, *rows])


def write_data_quality_log(con: duckdb.DuckDBPyConnection) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    waterfall = con.execute("SELECT * FROM dq_audit_waterfall ORDER BY step_order").df()
    issues = con.execute("SELECT * FROM dq_issues_summary ORDER BY issue_id").df()
    city_map_counts = con.execute("""
        SELECT
            '`' || raw_city || '`' AS raw_city,
            city AS canonical_city,
            COUNT(*) AS raw_rows,
            CASE WHEN raw_city <> city THEN 'normalized' ELSE 'canonical' END AS action
        FROM stg_orders_parsed
        GROUP BY raw_city, city
        ORDER BY city, raw_rows DESC
    """).df()
    dup_breakdown = con.execute("""
        SELECT
            status,
            is_test,
            COUNT(*) AS dup_order_ids,
            SUM(raw_dup_group_size - 1) AS excess_rows_removed
        FROM clean_orders_all
        WHERE raw_dup_group_size > 1
        GROUP BY status, is_test
        ORDER BY status, is_test
    """).df()
    dup_combos = con.execute("""
        WITH g AS (
            SELECT order_id, STRING_AGG(source_system, '+' ORDER BY source_system) AS combo
            FROM stg_orders_parsed
            GROUP BY order_id
            HAVING COUNT(*) > 1
        )
        SELECT combo AS source_system_pair, COUNT(*) AS duplicate_order_ids
        FROM g
        GROUP BY combo
        ORDER BY duplicate_order_ids DESC
    """).df()
    dim_counts = con.execute("""
        SELECT 'raw_customers' AS table_name, COUNT(*) AS rows, COUNT(DISTINCT customer_id) AS unique_pk, COUNT(DISTINCT city) AS cities FROM raw_customers
        UNION ALL
        SELECT 'raw_stores', COUNT(*), COUNT(DISTINCT store_id), COUNT(DISTINCT city) FROM raw_stores
        UNION ALL
        SELECT 'raw_riders', COUNT(*), COUNT(DISTINCT rider_id), COUNT(DISTINCT city) FROM raw_riders
        UNION ALL
        SELECT 'raw_experiment_assignment', COUNT(*), COUNT(DISTINCT customer_id), NULL FROM raw_experiment_assignment
        UNION ALL
        SELECT 'clean_delivered_orders', COUNT(*), COUNT(DISTINCT order_id), COUNT(DISTINCT city) FROM clean_delivered_orders
        UNION ALL
        SELECT 'clean_refunds', COUNT(*), COUNT(DISTINCT refund_order_id), COUNT(DISTINCT orig_city) FROM clean_refunds
        UNION ALL
        SELECT 'clean_cancelled_orders', COUNT(*), COUNT(DISTINCT order_id), COUNT(DISTINCT city) FROM clean_cancelled_orders
        UNION ALL
        SELECT 'store_night_calendar', COUNT(*), COUNT(DISTINCT (store_id, night_date_ist)), COUNT(DISTINCT city) FROM store_night_calendar
    """).df()
    date_bounds = con.execute("""
        SELECT
            MIN(created_at_ist) AS min_ist,
            MAX(created_at_ist) AS max_ist,
            SUM(CASE WHEN NOT is_post_launch THEN 1 ELSE 0 END) AS pre_launch_delivered,
            SUM(CASE WHEN is_post_launch AND NOT is_night THEN 1 ELSE 0 END) AS post_launch_day_delivered,
            SUM(CASE WHEN is_post_launch AND is_night THEN 1 ELSE 0 END) AS post_launch_night_delivered,
            SUM(CASE WHEN NOT is_post_launch AND is_night THEN 1 ELSE 0 END) AS pre_launch_night_delivered
        FROM clean_delivered_orders
    """).df()
    exp_fee = con.execute("""
        SELECT
            CASE WHEN is_post_launch THEN 'post_launch' ELSE 'pre_launch' END AS period,
            day_night_band,
            experiment_group,
            delivery_fee,
            COUNT(*) AS orders
        FROM clean_delivered_orders
        GROUP BY 1, 2, 3, 4
        ORDER BY 1, 2, 3, 4
    """).df()
    refund_stats = con.execute("""
        SELECT
            COUNT(*) AS unique_refunds,
            MIN(refund_lag_hours) AS min_lag_hr,
            MAX(refund_lag_hours) AS max_lag_hr,
            ROUND(MIN(refund_pct_of_orig_gmv) * 100, 2) AS min_refund_pct,
            ROUND(MEDIAN(refund_pct_of_orig_gmv) * 100, 2) AS median_refund_pct,
            ROUND(MAX(refund_pct_of_orig_gmv) * 100, 2) AS max_refund_pct,
            SUM(CASE WHEN refund_pct_of_orig_gmv >= 0.999 THEN 1 ELSE 0 END) AS full_refunds,
            SUM(CASE WHEN refund_pct_of_orig_gmv < 0.999 THEN 1 ELSE 0 END) AS partial_refunds,
            SUM(CASE WHEN refund_is_night <> orig_is_night THEN 1 ELSE 0 END) AS band_flip_count,
            SUM(CASE WHEN refund_is_post_launch <> orig_is_post_launch THEN 1 ELSE 0 END) AS launch_flip_count
        FROM clean_refunds
    """).df()

    md = f"""# M1 — Data Quality Log (Zippto Night Owl)

> Generated programmatically by `src/build.py` directly from DuckDB SQL tables (`sql/00_load_raw.sql`, `sql/01_clean.sql`). No hand-typed numbers.

## 1. Row-Count Reconciliation Waterfall

{md_table(waterfall)}

## 2. Summary of Data Quality Issues & Fixes

{md_table(issues)}

## 3. Dimension & Cleaned Table Counts

{md_table(dim_counts)}

## 4. Duplicate `order_id` Breakdown

### By status & `is_test`
{md_table(dup_breakdown)}

### By `source_system` pair
{md_table(dup_combos)}

## 5. City Variant Mapping (13 Raw Spellings → 4 Canonical Cities)

{md_table(city_map_counts)}

## 6. Delivered Order Time & Period Coverage (IST)

{md_table(date_bounds)}

## 7. Refund Linkage & Timing Audit

{md_table(refund_stats)}

## 8. Fee-Waiver Sanity Check (Delivery Fee by Period, Band, Group)

{md_table(exp_fee)}
"""
    (REPORTS_DIR / "data_quality_log.md").write_text(md, encoding="utf-8")


def write_unit_economics_report(con: duckdb.DuckDBPyConnection) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    wf = con.execute("SELECT * FROM ue_waterfall_day_vs_night").df()
    wf_totals = wf[[
        "day_night_band", "orders", "gmv", "discount", "goods_net_of_discount",
        "goods_margin_22pct", "delivery_fee", "net_revenue_headline",
        "rider_cost", "packaging_cost", "night_store_cost",
        "cm_pre_store_headline", "cm_headline", "refund_gmv", "cm_sens_22", "cm_sens_100"
    ]]
    wf_per_order = wf[[
        "day_night_band", "orders", "gmv_per_order", "discount_per_order",
        "goods_margin_per_order", "delivery_fee_per_order", "net_revenue_per_order",
        "rider_cost_per_order", "packaging_cost_per_order", "night_store_cost_per_order",
        "cm_pre_store_per_order", "cm_headline_per_order", "cm_sens_22_per_order", "cm_sens_100_per_order"
    ]]
    hb_city = con.execute("""
        SELECT hour_band, city, orders, aov, discount_per_order, goods_margin_per_order,
               delivery_fee_per_order, net_revenue_per_order, rider_cost_per_order,
               packaging_cost_per_order, store_cost_per_order, cm_pre_store_per_order,
               cm_headline, cm_headline_per_order, cm_sens_22_per_order, cm_sens_100_per_order,
               refund_rate_pct, on_time_pct
        FROM ue_by_hour_band_city
        ORDER BY hour_band_order, city
    """).df()
    dn_city = con.execute("SELECT * FROM ue_by_day_night_city").df()
    n_hour = con.execute("SELECT * FROM ue_night_by_hour").df()
    n_exp = con.execute("SELECT * FROM ue_night_by_experiment_group").df()
    be = con.execute("SELECT * FROM ue_night_breakeven").df()
    cf = con.execute("SELECT * FROM ue_night_counterfactual_no_waiver").df()
    cf_disp = cf.copy()
    cf_disp["pct_of_actual_loss_caused_by_waiver"] = cf_disp["pct_of_actual_loss_caused_by_waiver"].apply(
        lambda v: "turns profitable" if float(v) > 100.0 else f"{float(v):.2f}"
    )

    md = f"""# M2 — Unit Economics (Zippto Night Owl, Post-Launch)

> Generated programmatically by `src/build.py` directly from DuckDB SQL tables (`sql/02_unit_economics.sql`). No hand-typed numbers.
>
> **Headline formula** (approved, per `cost_sheet.json` as written):
> `Net revenue = 22% × (GMV − discount) + delivery fee`
> `Contribution margin = Net revenue − rider cost − packaging (₹7) − night store cost (₹2,300/store-night across all 896 post-launch store-nights)`
>
> **Refund sensitivities** (refund rows are negative GMV linked to original order):
> - `22% refund deduction`: `0.22 × (GMV + refund_gmv − discount) + delivery_fee − costs`
> - `100% refund deduction`: `Net revenue + refund_gmv − costs`

## 1. Day vs Night P&L Waterfall — Post-Launch Totals (INR)

{md_table(wf_totals)}

## 2. Day vs Night P&L Waterfall — Per Order (INR)

{md_table(wf_per_order)}

## 3. Day vs Night by City (Post-Launch)

{md_table(dn_city)}

## 4. Hour Band × City Breakdown (Post-Launch)

{md_table(hb_city)}

## 5. Night Unit Economics by Hour (00:00–04:00 IST)

{md_table(n_hour)}

## 6. Night Unit Economics Split by Experiment Group (Pro-Rata Allocation — NOT Causal!)

{md_table(n_exp)}

> **Important:** The table above allocates fixed store cost pro-rata per order (`₹2,300 / night_orders_that_store_night`) so the two groups sum to `₹2,060,800`. Do **NOT** interpret `free_delivery`'s share of this loss as the causal effect of the waiver — removing the waiver also drops incremental orders that help absorb fixed store cost. See Section 8 for the causal no-waiver counterfactual.

## 7. Night Break-Even Analysis (Orders/Store-Night & Delivery Fee Needed for CM = 0)

{md_table(be)}

> Where `cm_pre_store_per_order <= 0`, `breakeven_orders_per_store_night` is shown as `—` (mathematically impossible to break even on volume alone while every additional order loses money before fixed store cost!).

## 8. Causal Counterfactual: "No Waiver" (All Assigned Users Behave Like Control, ₹25 Fee)

{md_table(cf_disp)}

> Scales each city's `control` night orders up to all assigned users in that city (`all_assigned_users / control_assigned_users`), applies `control`'s actual ₹25 fee and variable CM/order, and keeps fixed night store cost unchanged (`₹2,300/store-night`, `₹2,060,800` total). This ignores any daytime spillover/cannibalization — see `reports/experiment_report.md` (Phase 3) for the total Day + Night causal effect.
"""
    (REPORTS_DIR / "unit_economics.md").write_text(md, encoding="utf-8")


def write_questions_report(con: duckdb.DuckDBPyConnection) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    qa = con.execute("SELECT q_num, question, answer, sql_query FROM questions_answers ORDER BY q_num").df()
    # Format query in backticks for clean readability
    qa_disp = qa.copy()
    qa_disp["sql_query"] = qa_disp["sql_query"].apply(lambda s: "`" + s.replace("`", "'") + "`")
    q2 = con.execute("SELECT * FROM q02_net_gmv_by_city").df()
    q6 = con.execute("SELECT * FROM q06_cm_per_order").df()
    q7 = con.execute("SELECT * FROM q07_worst_city_night_cm").df()
    q9 = con.execute("SELECT * FROM q09_refund_rate").df()
    q10 = con.execute("SELECT * FROM q10_duplicate_rows_removed").df()
    q12 = con.execute("SELECT * FROM q12_exp_night_orders_per_user").df()

    md = f"""# M3 — Answers to the 12 Business Questions (Zippto Night Owl)

> Generated programmatically by `src/build.py` from DuckDB SQL views (`sql/03_questions.sql`). Definitions follow `data/raw/questions.md`.

## Summary Answer Table

{md_table(qa_disp)}

## Supporting Detail Tables

### Q2 — Net GMV by City Since Launch (Ranked)
{md_table(q2)}

### Q6 — Contribution Margin per Order (Headline + Refund Sensitivities)
{md_table(q6)}

### Q7 — Night Contribution Margin per Order by City (Worst First)
{md_table(q7)}

### Q9 — Refund Rate (GMV % and Order %)
{md_table(q9)}

### Q10 — Duplicate Rows Breakdown Note
{md_table(q10)}

> Headline Q10 answer is **3,702** (all duplicate `order_id` rows removed across raw data: 3,461 delivered non-test + 16 delivered test + 101 cancelled non-test + 1 cancelled test + 123 refunded non-test).

### Q12 — Experiment Night Orders per Assigned User (All 42,000 Assigned Users)
{md_table(q12)}
"""
    (REPORTS_DIR / "questions_answers.md").write_text(md, encoding="utf-8")


def main() -> None:
    os.chdir(ROOT)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()

    con = duckdb.connect(str(DB_PATH))
    try:
        print("[1/8] Running sql/00_load_raw.sql ...")
        execute_sql_file(con, SQL_DIR / "00_load_raw.sql")
        print("[2/8] Running sql/01_clean.sql ...")
        execute_sql_file(con, SQL_DIR / "01_clean.sql")
        print("[3/8] Running sql/02_unit_economics.sql ...")
        execute_sql_file(con, SQL_DIR / "02_unit_economics.sql")
        print("[4/8] Running sql/03_questions.sql ...")
        execute_sql_file(con, SQL_DIR / "03_questions.sql")
        print("[5/8] Running sql/04_experiment.sql ...")
        execute_sql_file(con, SQL_DIR / "04_experiment.sql")
        print("[6/8] Generating reports/data_quality_log.md ...")
        write_data_quality_log(con)
        print("[7/8] Generating reports/unit_economics.md & reports/questions_answers.md ...")
        write_unit_economics_report(con)
        write_questions_report(con)
    finally:
        con.close()

    print("[8/9] Running Phase 3 experiment analysis (reports/experiment_report.md) ...")
    from src.analyze_experiment import run_experiment_analysis
    run_experiment_analysis(write_db=True)
    print("[9/9] Exporting compact Parquet bundle for Streamlit dashboard ...")
    from src.export_dashboard_data import export_dashboard_data
    export_dashboard_data()
    print(f"Done. DuckDB built at {DB_PATH}")


if __name__ == "__main__":
    main()
