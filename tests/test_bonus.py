"""Verification tests for Bonus 1 & Bonus 2 (and M1–M7 immutability check)."""

from __future__ import annotations

from pathlib import Path
import duckdb
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
PROC_DIR = ROOT / "data" / "processed"
DB_PATH = PROC_DIR / "zippto.duckdb"


def test_bonus_artifacts_exist():
    for p in [
        ROOT / "reports" / "bonus_report.md",
        PROC_DIR / "bonus_day_behavior.parquet",
        PROC_DIR / "bonus_night_forecast.parquet",
        PROC_DIR / "bonus_forecast_backtest.parquet",
    ]:
        assert p.exists(), f"Missing bonus artifact: {p}"


def test_bonus_1_user_counts_reconcile_with_m4():
    b1 = pd.read_parquet(PROC_DIR / "bonus_day_behavior.parquet")
    unm = b1[b1["group"].str.contains("unmatched")]
    assert int(unm["users"].sum()) == 42000
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        n_night = con.execute("SELECT COUNT(*) FROM exp_user_metrics WHERE post_night_orders >= 1").fetchone()[0]
    finally:
        con.close()
    assert int(unm.loc[unm["group"].str.startswith("Night"), "users"].iloc[0]) == n_night


def test_bonus_2_forecast_shape_and_interval_ordering():
    fc = pd.read_parquet(PROC_DIR / "bonus_night_forecast.parquet")
    assert len(fc) == 16
    assert set(fc["city"]) == {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}
    assert set(fc["week_num"]) == {17, 18, 19, 20}
    assert (fc["no_waiver_lo95"] <= fc["no_waiver_lo80"]).all()
    assert (fc["no_waiver_lo80"] <= fc["no_waiver_pred"]).all()
    assert (fc["no_waiver_pred"] <= fc["no_waiver_hi80"]).all()
    assert (fc["no_waiver_hi80"] <= fc["no_waiver_hi95"]).all()
    assert (fc["with_waiver_lo95"] <= fc["with_waiver_pred"]).all()
    assert (fc["with_waiver_pred"] <= fc["with_waiver_hi95"]).all()
    assert (fc["with_waiver_pred"] >= fc["no_waiver_pred"]).all()


def test_bonus_2_backtest_table():
    bt = pd.read_parquet(PROC_DIR / "bonus_forecast_backtest.parquet")
    assert len(bt) == 6
    assert (bt["mae_orders"] > 0).all()
    assert (bt["rmse_orders"] >= bt["mae_orders"]).all()


def test_m1_m7_numbers_unchanged():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        assert con.execute("SELECT delivered_orders FROM q01_delivered_orders").fetchone()[0] == 316981
        assert con.execute("SELECT duplicate_rows_removed FROM q10_duplicate_rows_removed").fetchone()[0] == 3702
        assert con.execute("SELECT raw_utc_rows FROM q11_utc_raw_rows").fetchone()[0] == 102224
        cm_n = con.execute("SELECT cm_headline FROM ue_waterfall_day_vs_night WHERE day_night_band='night'").fetchone()[0]
        assert abs(cm_n - (-631513.43)) < 0.01
        cf_n = con.execute("SELECT cf_total_cm FROM ue_night_counterfactual_no_waiver WHERE city='ALL CITIES'").fetchone()[0]
        assert abs(cf_n - (-368028.92)) < 0.01
        # Confirm no bonus_* tables were created inside zippto.duckdb
        tbls = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
        assert not any(t.startswith("bonus_") for t in tbls)
    finally:
        con.close()
