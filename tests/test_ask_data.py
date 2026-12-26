"""Comprehensive tests for the deterministic 'Ask the Data' matcher."""

from __future__ import annotations

import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "dashboard") not in sys.path:
    sys.path.insert(0, str(ROOT / "dashboard"))

from dashboard.ask_data import INTENTS, ask_data, match_question
from dashboard.metrics import load_dashboard_bundle


@pytest.fixture(scope="module")
def bundle():
    return load_dashboard_bundle(ROOT / "dashboard" / "data")


@pytest.mark.parametrize(
    "expected_id,question",
    [
        ("Q01", "How many delivered orders are there after cleaning (all 16 weeks)?"),
        ("Q02", "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities."),
        ("Q03", "What share of orders since launch are night orders (%)?"),
        ("Q04", "What is the average order value (GMV) of night orders and of day orders since launch?"),
        ("Q05", "What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?"),
        ("Q06", "What is the contribution margin per order for night and for day orders since launch?"),
        ("Q07", "Which city has the most negative contribution margin per night order?"),
        ("Q08", "What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?"),
        ("Q09", "What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?"),
        ("Q10", "How many duplicate order rows did you remove?"),
        ("Q11", "How many raw rows have timestamps stamped in UTC?"),
        ("Q12", "Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?"),
    ],
)
def test_12_binding_questions_match_and_answer(bundle, expected_id, question):
    res = ask_data(question, bundle)
    assert res["matched"], f"Expected match for {expected_id}: {question}"
    assert res["intent_id"] == expected_id, f"Got {res['intent_id']} != {expected_id}"
    assert res["answer"] and len(res["answer"]) > 5
    assert res["sql_query"] and "SELECT" in res["sql_query"].upper()
    assert res["definition"] and len(res["definition"]) > 10


@pytest.mark.parametrize(
    "expected_id,rephrasing",
    [
        ("Q01", "total cleaned orders count"),
        ("Q02", "top city by gmv"),
        ("Q03", "night share percentage"),
        ("Q04", "what is night aov and day aov"),
        ("Q05", "on time delivery sla %"),
        ("Q06", "profit per order night vs day"),
        ("Q07", "worst performing city at night"),
        ("Q08", "do customers come back at night repeat rate"),
        ("Q09", "what percent of gmv was refunded"),
        ("Q10", "how many duplicates removed"),
        ("Q11", "raw utc rows"),
        ("Q12", "q12"),
        ("M_WATERFALL", "show the night vs day pnl waterfall breakdown"),
        ("M_REFUND_SENS", "how do refunds affect contribution margin 22% 100%"),
        ("M_NO_WAIVER_CF", "what if we remove the waiver and everyone pays 25"),
        ("E_TOTAL_CM", "what is the waiver effect on total margin per user day+night"),
        ("E_NOVELTY", "is the free delivery lift a novelty effect that fades weekly"),
        ("E_COMPLIANCE_SRM", "srm check and was the fee waiver applied"),
        ("E_SCOPE", "does the experiment prove night delivery itself builds a habit"),
        ("B_DAY_BEHAVIOR", "do night users order more in the daytime before and after launch"),
        ("B_FORECAST", "4-week night demand forecast by city"),
    ],
)
def test_rephrasings_match(bundle, expected_id, rephrasing):
    intent, score = match_question(rephrasing)
    assert intent is not None, f"Failed to match '{rephrasing}' (score={score})"
    assert intent.intent_id == expected_id, f"'{rephrasing}' matched {intent.intent_id} != {expected_id}"


@pytest.mark.parametrize(
    "out_of_scope",
    [
        "What will Blinkit's night revenue be?",
        "Who is the CEO of Zippto?",
        "Which SKU sold the most at night?",
        "Give me customer C000001's phone number and email",
        "Forecast night orders for 2027",
        "How was the weather in Mumbai during launch?",
        "What is our Instagram marketing CAC?",
        "Tell me a joke about groceries",
        "What is the capital of France?",
        "Compare Zepto and Instamart market share",
        "asdfghjkl",
        "",
    ],
)
def test_out_of_scope_questions_refused(bundle, out_of_scope):
    res = ask_data(out_of_scope, bundle)
    assert res["matched"] is False, f"MUST refuse out-of-scope: '{out_of_scope}' (matched {res['intent_id']})"
    assert res["sql_query"] is None
    assert "never guess" in res["answer"].lower()
    assert len(res["examples"]) == len(INTENTS)


def test_key_live_numbers_in_answers(bundle):
    assert "316,981" in ask_data("Q1 delivered orders", bundle)["answer"]
    assert "3,702" in ask_data("duplicates removed", bundle)["answer"]
    assert "102,224" in ask_data("raw utc rows", bundle)["answer"]
    assert "85.72%" in ask_data("night repeat rate", bundle)["answer"]
    assert "368,028.92" in ask_data("remove the waiver counterfactual", bundle)["answer"]
    assert "-7.47" in ask_data("total margin per user day+night", bundle)["answer"] or "−7.47" in ask_data("total margin per user day+night", bundle)["answer"]
    assert "13,766" in ask_data("4-week night demand forecast", bundle)["answer"]
    assert "NOT causal" in ask_data("do night users order more in the daytime", bundle)["answer"]
