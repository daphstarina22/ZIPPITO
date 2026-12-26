"""Tests for the 'What would have to be true?' night-store consolidation calculator."""

from __future__ import annotations

import sys
from pathlib import Path
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dashboard.metrics import ALL_CITIES, compute_store_consolidation_scenario


@pytest.fixture(scope="module")
def cf():
    return pd.read_parquet(ROOT / "dashboard" / "data" / "counterfactual_no_waiver.parquet")


@pytest.mark.parametrize("city", list(ALL_CITIES))
def test_4_stores_100pct_zero_extra_equals_existing_counterfactual(cf, city):
    ref = cf.loc[cf["city"] == city].iloc[0]
    res = compute_store_consolidation_scenario(cf, city, n_stores=4, retention_pct=100.0, extra_rider_cost=0.0)
    assert abs(res["night_margin_total"] - float(ref["cf_total_cm"])) < 0.01
    assert abs(res["night_margin_per_order"] - float(ref["cf_cm_per_order"])) <= 0.01
    assert abs(res["retained_orders"] - float(ref["cf_orders_no_waiver"])) < 0.1
    assert res["fixed_store_cost"] == 4 * 56 * 2300.0


def test_2_store_breakeven_retention_values(cf):
    hyd = compute_store_consolidation_scenario(cf, "Hyderabad", n_stores=2, retention_pct=100.0, extra_rider_cost=0.0)
    gur = compute_store_consolidation_scenario(cf, "Gurugram", n_stores=2, retention_pct=100.0, extra_rider_cost=0.0)
    mum = compute_store_consolidation_scenario(cf, "Mumbai", n_stores=2, retention_pct=100.0, extra_rider_cost=0.0)
    blr = compute_store_consolidation_scenario(cf, "Bengaluru", n_stores=2, retention_pct=100.0, extra_rider_cost=0.0)
    assert 84.0 <= hyd["min_retention_pct_for_be"] <= 85.2
    assert 88.6 <= gur["min_retention_pct_for_be"] <= 89.8
    assert 50.0 <= mum["min_retention_pct_for_be"] <= 51.2
    assert 43.0 <= blr["min_retention_pct_for_be"] <= 44.2


def test_extra_rider_cost_and_infeasible_case(cf):
    base = compute_store_consolidation_scenario(cf, "Hyderabad", n_stores=2, retention_pct=90.0, extra_rider_cost=0.0)
    hi = compute_store_consolidation_scenario(cf, "Hyderabad", n_stores=2, retention_pct=90.0, extra_rider_cost=10.0)
    assert hi["night_margin_total"] < base["night_margin_total"]
    assert hi["min_retention_pct_for_be"] > 100.0  # >100% needed with +Rs10 rider cost!

    infeas = compute_store_consolidation_scenario(cf, "Hyderabad", n_stores=2, retention_pct=100.0, extra_rider_cost=70.0)
    assert infeas["adj_var_cm_per_order"] <= 0
    assert infeas["min_retention_pct_for_be"] is None


def test_zero_retention_equals_negative_fixed_cost(cf):
    res = compute_store_consolidation_scenario(cf, "Gurugram", n_stores=2, retention_pct=0.0, extra_rider_cost=0.0)
    assert res["retained_orders"] == 0.0
    assert res["night_margin_total"] == -2 * 56 * 2300.0
    assert res["night_margin_per_order"] is None


def test_fewer_stores_strictly_improves_margin_at_fixed_retention(cf):
    r4 = compute_store_consolidation_scenario(cf, "Gurugram", n_stores=4, retention_pct=80.0, extra_rider_cost=5.0)
    r2 = compute_store_consolidation_scenario(cf, "Gurugram", n_stores=2, retention_pct=80.0, extra_rider_cost=5.0)
    assert r2["night_margin_total"] - r4["night_margin_total"] == pytest.approx(2 * 56 * 2300.0, abs=0.02)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"n_stores": 0, "retention_pct": 100.0, "extra_rider_cost": 0.0},
        {"n_stores": 5, "retention_pct": 100.0, "extra_rider_cost": 0.0},
        {"n_stores": 2, "retention_pct": -10.0, "extra_rider_cost": 0.0},
        {"n_stores": 2, "retention_pct": 150.0, "extra_rider_cost": 0.0},
        {"n_stores": 2, "retention_pct": 80.0, "extra_rider_cost": -20.0},
    ],
)
def test_invalid_inputs_raise_value_error(cf, kwargs):
    with pytest.raises(ValueError):
        compute_store_consolidation_scenario(cf, "Mumbai", **kwargs)

