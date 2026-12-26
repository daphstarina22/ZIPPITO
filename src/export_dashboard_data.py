"""Exports compact Parquet files into dashboard/data/ for standalone deployment.

Streamlit Community Cloud reads ONLY these compact processed Parquet files
(never raw CSVs and never zippto.duckdb).
"""

from __future__ import annotations

from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "zippto.duckdb"
OUT_DIR = ROOT / "dashboard" / "data"


def export_dashboard_data() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        # Compact order-level Parquet (integer customer_key for minimal size while
        # enabling exact filter-aware repeat rate across ANY filter combination).
        orders_out = OUT_DIR / "fact_orders_compact.parquet"
        con.execute(f"""
            COPY (
                SELECT
                    CAST(SUBSTRING(customer_id, 2) AS INTEGER) AS customer_key,
                    city,
                    store_id,
                    hour_ist::TINYINT AS hour_ist,
                    hour_band,
                    day_night_band,
                    is_post_launch,
                    week_num::TINYINT AS week_num,
                    experiment_group,
                    is_on_time,
                    has_refund,
                    ROUND(gmv, 2) AS gmv,
                    ROUND(discount, 2) AS discount,
                    ROUND(delivery_fee, 2) AS delivery_fee,
                    ROUND(refund_gmv, 2) AS refund_gmv,
                    ROUND(rider_cost, 2) AS rider_cost,
                    ROUND(packaging_cost, 2) AS packaging_cost,
                    night_store_cost_alloc,
                    cm_pre_store_headline,
                    cm_pre_store_sens_22,
                    cm_pre_store_sens_100
                FROM fact_orders
                ORDER BY week_num, city, store_id, hour_ist
            ) TO '{orders_out.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD, COMPRESSION_LEVEL 9);
        """)

        # Tiny calendar & precomputed summary Parquet tables
        exports = {
            "store_night_calendar.parquet": "SELECT store_id, city, night_date_ist, week_num, night_orders, store_night_cost_inr, is_zero_order_store_night FROM store_night_calendar",
            "exp_treatment_effects.parquet": "SELECT * FROM exp_treatment_effects",
            "exp_balance_tests.parquet": "SELECT * FROM exp_balance_tests",
            "exp_compliance.parquet": "SELECT * FROM exp_compliance",
            "exp_weekly_effects.parquet": "SELECT * FROM exp_weekly_effects",
            "exp_robustness_checks.parquet": "SELECT * FROM exp_robustness_checks",
            "exp_city_effects.parquet": "SELECT * FROM exp_city_effects",
            "exp_diagnostics.parquet": "SELECT * FROM exp_diagnostics",
            "counterfactual_no_waiver.parquet": "SELECT * FROM ue_night_counterfactual_no_waiver",
            "dq_audit_waterfall.parquet": "SELECT * FROM dq_audit_waterfall ORDER BY step_order",
            "dq_issues_summary.parquet": "SELECT * FROM dq_issues_summary ORDER BY issue_id",
            "questions_answers.parquet": "SELECT * FROM questions_answers ORDER BY q_num",
        }
        for fname, sql in exports.items():
            out = OUT_DIR / fname
            con.execute(f"COPY ({sql}) TO '{out.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD);")

        total_mb = sum(p.stat().st_size for p in OUT_DIR.glob("*.parquet")) / (1024 * 1024)
        for p in sorted(OUT_DIR.glob("*.parquet")):
            print(f"  {p.name:36s} {p.stat().st_size / 1024:8.1f} KB")
        print(f"Total dashboard/data size: {total_mb:.2f} MB")
    finally:
        con.close()


if __name__ == "__main__":
    export_dashboard_data()
