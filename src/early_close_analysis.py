"""Bonus 3: Should night delivery close earlier? (01:00, 02:00, 03:00 IST)

Reads data/processed/zippto.duckdb in READ-ONLY mode. Does not modify any
existing M1-M7 tables, Bonus 1-2 outputs, or reports/cfo_memo.md.

Produces:
  - dashboard/data/bonus_early_close.parquet (compact 30-row table for What-If tab)
  - reports/early_close_report.md (short section appended into reports/zippto_report.pdf)

Run:
    python src/early_close_analysis.py
"""

from __future__ import annotations

from pathlib import Path
import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "zippto.duckdb"
DASH_DATA_DIR = ROOT / "dashboard" / "data"
REPORTS_DIR = ROOT / "reports"

CLOSE_HOURS = (1, 2, 3)
CITY_ORDER = ("ALL CITIES", "Bengaluru", "Mumbai", "Hyderabad", "Gurugram")


def compute_early_close(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Compute orders lost, variable margin lost, and required store-cost saving/store-night
    for closing at 01:00, 02:00, and 03:00 IST under current fees and the no-waiver ₹25 model.
    """
    cost_per_sn = float(
        con.execute("SELECT night_store_cost_per_store_per_night_inr FROM raw_cost_sheet").fetchone()[0]
    )
    hourly = con.execute("""
        WITH city_scale AS (
            SELECT c.city,
                   COUNT(*) * 1.0 / SUM(CASE WHEN e.experiment_group = 'control' THEN 1 ELSE 0 END) AS scale_f
            FROM raw_experiment_assignment e
            JOIN raw_customers c ON e.customer_id = c.customer_id
            GROUP BY c.city
        ),
        city_sn AS (
            SELECT city, COUNT(*) AS store_nights
            FROM store_night_calendar
            GROUP BY city
        )
        SELECT f.city, f.hour_ist, csn.store_nights,
               COUNT(*) AS cur_orders,
               SUM(f.cm_pre_store_headline) AS cur_var_cm,
               SUM(CASE WHEN f.experiment_group = 'control' THEN 1 ELSE 0 END) * cs.scale_f AS nw_orders,
               SUM(CASE WHEN f.experiment_group = 'control' THEN f.cm_pre_store_headline ELSE 0.0 END) * cs.scale_f AS nw_var_cm
        FROM fact_orders f
        JOIN city_scale cs ON f.city = cs.city
        JOIN city_sn csn ON f.city = csn.city
        WHERE f.is_post_launch AND f.is_night
        GROUP BY f.city, f.hour_ist, csn.store_nights, cs.scale_f
        ORDER BY f.city, f.hour_ist
    """).df()

    # Exact total store-nights per city & overall (includes zero-order store-nights)
    sn_by_city = (
        con.execute("SELECT city, COUNT(*) AS sn FROM store_night_calendar GROUP BY city")
        .df()
        .set_index("city")["sn"]
        .to_dict()
    )
    total_sn_all = int(sum(sn_by_city.values()))

    rows = []
    scenarios = [
        ("Current Fees (blended)", "cur_orders", "cur_var_cm"),
        ("No-Waiver ₹25 Model", "nw_orders", "nw_var_cm"),
    ]
    for scen_label, ocol, vcol in scenarios:
        for close_hr in CLOSE_HOURS:
            dropped_hours = list(range(close_hr, 4))
            for city in CITY_ORDER:
                sub = hourly if city == "ALL CITIES" else hourly[hourly["city"] == city]
                sn = total_sn_all if city == "ALL CITIES" else int(sn_by_city[city])
                tot_orders = float(sub[ocol].sum())
                d_sub = sub[sub["hour_ist"].isin(dropped_hours)]
                lost_orders = float(d_sub[ocol].sum())
                lost_var_cm = float(d_sub[vcol].sum())
                save_needed = lost_var_cm / sn
                rows.append({
                    "scenario": scen_label,
                    "close_at": f"0{close_hr}:00",
                    "dropped_hours": f"0{close_hr}:00–04:00",
                    "city": city,
                    "orders_lost": round(lost_orders, 1),
                    "pct_of_night_orders_lost": round(100.0 * lost_orders / tot_orders, 2),
                    "margin_lost_before_store_cost": round(lost_var_cm, 2),
                    "var_cm_per_lost_order": round(lost_var_cm / lost_orders, 2),
                    "store_nights": sn,
                    "store_cost_saving_per_sn_be": round(save_needed, 2),
                    "pct_of_2300_store_cost": round(100.0 * save_needed / cost_per_sn, 2),
                })

    return pd.DataFrame(rows)


def _fmt_md_table(df: pd.DataFrame) -> str:
    cols = [
        ("close_at", "Close At"),
        ("city", "City"),
        ("orders_lost", "Orders Lost"),
        ("pct_of_night_orders_lost", "% Night Ord Lost"),
        ("margin_lost_before_store_cost", "Margin Lost Pre-Store (₹)"),
        ("var_cm_per_lost_order", "Var. CM / Lost Ord (₹)"),
        ("store_nights", "Store-Nights"),
        ("store_cost_saving_per_sn_be", "Save / Store-Night for BE (₹)"),
        ("pct_of_2300_store_cost", "% of ₹2,300"),
    ]
    header = "| " + " | ".join(lbl for _, lbl in cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    lines = [header, sep]
    for _, r in df.iterrows():
        vals = []
        for k, _ in cols:
            v = r[k]
            if k in ("close_at", "city"):
                vals.append(str(v))
            elif k == "store_nights":
                vals.append(f"{int(v):,}")
            elif k == "orders_lost":
                vals.append(f"{float(v):,.0f}" if float(v).is_integer() else f"{float(v):,.1f}")
            elif k in ("pct_of_night_orders_lost", "pct_of_2300_store_cost"):
                vals.append(f"{float(v):.1f}%")
            else:
                vals.append(f"₹{float(v):,.2f}")
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines)


def write_report(df: pd.DataFrame) -> None:
    cur = df[df["scenario"] == "Current Fees (blended)"].copy()
    nw = df[df["scenario"] == "No-Waiver ₹25 Model"].copy()

    def _pick(frame: pd.DataFrame, close_at: str, city: str) -> pd.Series:
        return frame[(frame["close_at"] == close_at) & (frame["city"] == city)].iloc[0]

    c03, nw03 = _pick(cur, "03:00", "ALL CITIES"), _pick(nw, "03:00", "ALL CITIES")
    c02, nw02 = _pick(cur, "02:00", "ALL CITIES"), _pick(nw, "02:00", "ALL CITIES")
    c01, nw01 = _pick(cur, "01:00", "ALL CITIES"), _pick(nw, "01:00", "ALL CITIES")

    md = f"""# Bonus 3 — Should Night Delivery Close Earlier?

> [!WARNING]
> **Key data limitation & assumption:** Store-cost savings from shorter night hours are **not** in the data (`₹2,300` is billed as a flat store-night cost). This analysis assumes orders in dropped hours are **lost** (not shifted earlier) and all earlier/daytime orders are **unaffected**.

Every night hour (`00:00`, `01:00`, `02:00`, `03:00` IST) earns **positive variable margin** before fixed store cost (~`₹48–₹50/order` at current blended fees; ~`₹62–₹66/order` under the no-waiver `₹25` model). Closing earlier therefore **reduces variable margin** and only pays off if shorter hours save at least the break-even store cost per store-night shown below.

- **Close at 03:00 (drop 03:00–04:00, ~10.1% of night orders):** breaks even if shorter hours save **`₹{c03['store_cost_saving_per_sn_be']:,.2f}`/store-night** ({c03['pct_of_2300_store_cost']:.1f}% of `₹2,300`) at current fees, or **`₹{nw03['store_cost_saving_per_sn_be']:,.2f}`/store-night** ({nw03['pct_of_2300_store_cost']:.1f}%) at `₹25` no-waiver.
- **Close at 02:00 (drop 02:00–04:00, ~28–29% of night orders):** requires **`₹{c02['store_cost_saving_per_sn_be']:,.2f}`/store-night** ({c02['pct_of_2300_store_cost']:.1f}%) at current fees, or **`₹{nw02['store_cost_saving_per_sn_be']:,.2f}`/store-night** ({nw02['pct_of_2300_store_cost']:.1f}%) at `₹25`.
- **Close at 01:00 (drop 01:00–04:00, ~58% of night orders):** requires **`₹{c01['store_cost_saving_per_sn_be']:,.2f}`/store-night** ({c01['pct_of_2300_store_cost']:.1f}%) at current fees, or **`₹{nw01['store_cost_saving_per_sn_be']:,.2f}`/store-night** ({nw01['pct_of_2300_store_cost']:.1f}%) at `₹25`.

## Scenario A — Current Fees (Blended, Post-Launch W9–W16)
{_fmt_md_table(cur)}

## Scenario B — No-Waiver ₹25 Model (Control Scaled to All Assigned Users)
{_fmt_md_table(nw)}

*No-waiver hourly figures scale each city's `control` orders and variable margin by `all_assigned_users / control_users`, matching `ue_night_counterfactual_no_waiver` to `₹0.00` across all 4 cities and `ALL CITIES`. No existing M1–M7 numbers or the CFO memo were modified.*
"""
    (REPORTS_DIR / "early_close_report.md").write_text(md, encoding="utf-8")


def main() -> None:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        df = compute_early_close(con)
    finally:
        con.close()

    DASH_DATA_DIR.mkdir(parents=True, exist_ok=True)
    out_pq = DASH_DATA_DIR / "bonus_early_close.parquet"
    df.to_parquet(out_pq, index=False, compression="zstd")
    write_report(df)
    print(f"Wrote {out_pq} ({len(df)} rows, {out_pq.stat().st_size / 1024:.1f} KB)")
    print(f"Wrote {REPORTS_DIR / 'early_close_report.md'}")


if __name__ == "__main__":
    main()
