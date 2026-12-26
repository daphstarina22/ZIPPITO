"""Tests for the exact-match Guided Question Tool (replaces fuzzy matcher)."""

from __future__ import annotations

import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "dashboard") not in sys.path:
    sys.path.insert(0, str(ROOT / "dashboard"))

from dashboard.ask_data import (
    VERIFIED_QUESTIONS,
    answer_question,
    list_verified_questions,
    run_verified_question,
)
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
def test_12_original_questions_exact_match(bundle, expected_id, question):
    res = answer_question(question, bundle)
    assert res["matched"] is True
    assert res["question_id"] == expected_id
    assert res["canonical_question"] == question
    assert res["answer"] and len(res["answer"]) > 5
    assert res["sql_query"] and "SELECT" in res["sql_query"].upper()
    assert res["definition"] and len(res["definition"]) > 10


def test_normalization_case_punctuation_whitespace(bundle):
    res = answer_question("   HOW   many delivered ORDERS are there after cleaning (all 16 weeks)???  ", bundle)
    assert res["matched"] is True
    assert res["question_id"] == "Q01"
    assert "316,981" in res["answer"]


def test_all_21_canonical_questions_and_aliases_run(bundle):
    for vq in list_verified_questions():
        r = run_verified_question(vq.question_id, bundle)
        assert r["matched"] is True
        assert r["canonical_question"] == vq.canonical_question
        assert r["answer"]
        for al in vq.aliases:
            ra = answer_question(al, bundle)
            assert ra["matched"] is True and ra["question_id"] == vq.question_id


def test_key_live_numbers(bundle):
    assert "316,981" in answer_question("q1", bundle)["answer"]
    assert "3,702" in answer_question("q10", bundle)["answer"]
    assert "102,224" in answer_question("q11", bundle)["answer"]
    assert "85.72%" in answer_question("q8", bundle)["answer"]
    assert "368,028.92" in answer_question("no-waiver counterfactual", bundle)["answer"]
    assert "-7.47" in answer_question("total margin per user effect", bundle)["answer"]
    assert "13,766" in answer_question("4-week night demand forecast", bundle)["answer"]
    assert "NOT causal" in answer_question("day ordering behaviour of night users", bundle)["answer"]


def test_unmatched_gives_up_to_3_suggestions_and_no_answer(bundle):
    res = answer_question("What was Mumbai's night on-time % before launch?", bundle)
    assert res["matched"] is False
    assert res["message"] == "I can't answer that exactly."
    assert res["answer"] is None
    assert res["sql_query"] is None
    assert 1 <= len(res["suggestions"]) <= 3


# All 100 adversarial stress-test questions:
# EVERY question must return either the exact correct answer OR NO answer (matched=False).
STRESS_100: list[tuple[str, str]] = [
    ("Which city has the least negative contribution margin per night order?", "refuse"),
    ("Which city is the best performing at night?", "refuse"),
    ("Which city has the lowest net GMV since launch?", "Q02"),
    ("Which city is the smallest by GMV?", "Q02"),
    ("Which city has the highest night margin per order?", "refuse"),
    ("Which band has the worst on-time %?", "Q05"),
    ("Which band has the best on-time %?", "Q05"),
    ("Which city has the highest refund rate?", "refuse"),
    ("Which city has the lowest AOV?", "refuse"),
    ("Which city has the most repeat customers at night?", "refuse"),
    ("Which city has the fewest night orders?", "refuse"),
    ("What is the cheapest rider cost hour?", "refuse"),
    ("What is the most expensive day hour for riders?", "refuse"),
    ("What is the minimum order value?", "refuse"),
    ("What is the maximum order value?", "refuse"),
    ("How many delivered orders were NOT at night?", "refuse"),
    ("How many orders were NOT delivered?", "refuse"),
    ("What is the net GMV excluding Bengaluru?", "refuse"),
    ("What is the night contribution margin without refunds?", "refuse"),
    ("What is the on-time % not after launch?", "refuse"),
    ("What % of night orders were NOT on time?", "refuse"),
    ("What % of night customers did NOT repeat?", "refuse"),
    ("How many stores are NOT night enabled?", "refuse"),
    ("What is the AOV for non-control users?", "refuse"),
    ("Do not include free delivery, what is the night repeat rate?", "refuse"),
    ("Exclude Mumbai from night share", "refuse"),
    ("How many assigned users had zero orders?", "refuse"),
    ("What is the median order value at night?", "refuse"),
    ("What is the median delivery time?", "refuse"),
    ("What is the 95th percentile delivery minutes?", "refuse"),
    ("What is the total discount given since launch?", "refuse"),
    ("What is the total rider cost post-launch?", "refuse"),
    ("What is the total packaging cost?", "refuse"),
    ("What is the total net revenue?", "refuse"),
    ("What is the percent change in day orders before vs after launch?", "refuse"),
    ("What is the ratio of night AOV to day AOV?", "refuse"),
    ("What is the standard deviation of GMV?", "refuse"),
    ("How many unique customers are there?", "refuse"),
    ("How many riders do we have?", "refuse"),
    ("How many stores are there?", "refuse"),
    ("What is the cancellation rate %?", "refuse"),
    ("What percent of orders used a promo code?", "refuse"),
    ("What is the average discount per night order?", "refuse"),
    ("How many delivered orders in Delhi?", "refuse"),
    ("What is Chennai's night on-time %?", "refuse"),
    ("What is Pune's night contribution margin?", "refuse"),
    ("What is Kolkata's AOV?", "refuse"),
    ("What is Noida's night share?", "refuse"),
    ("What is Jaipur's refund rate?", "refuse"),
    ("What is Ahmedabad's night repeat rate?", "refuse"),
    ("What is Kochi's net GMV?", "refuse"),
    ("What is the 4-week night demand forecast for Goa?", "refuse"),
    ("What is New York's night margin?", "refuse"),
    ("What is store SXXX99's night margin?", "refuse"),
    ("How many orders did rider RBEN999 deliver?", "refuse"),
    ("deliverd ordrs after clening", "Q01"),
    ("mumbay nite ontime %", "refuse"),
    ("benglore night margn", "refuse"),
    ("hydrabad worst city night margin", "refuse"),
    ("gurgaun nite repeat rate", "refuse"),
    ("dupicate rows removd", "Q10"),
    ("refnd rait night day", "Q09"),
    ("avrage ordr valu night day", "Q04"),
    ("experimnt lifft free delivry", "Q12"),
    ("utc tymstamps raw", "Q11"),
    ("forcast next 4 wks", "B_FORECAST"),
    ("novlty fect fading", "E_NOVELTY"),
    ("warehous cost at nite", "refuse"),
    ("What is the night share and the night repeat rate?", "refuse"),
    ("How many duplicate rows and how many UTC rows?", "refuse"),
    ("What is the AOV and refund rate?", "refuse"),
    ("Compare Bengaluru GMV and Hyderabad margin", "refuse"),
    ("Show on-time % and forecast next 4 weeks", "refuse"),
    ("What is Q1 and Q12?", "refuse"),
    ("Give me the margin waterfall and SRM check", "refuse"),
    ("What is the night repeat rate and do night users order more in the day?", "refuse"),
    ("Tell me Mumbai AOV and Gurugram on-time %", "refuse"),
    ("What is the total CM effect and novelty slope?", "refuse"),
    ("How many orders were cancelled and refunded?", "refuse"),
    ("Q5 and Q9 please", "refuse"),
    ("Why is Hyderabad losing money at night?", "refuse"),
    ("Why did the fee-waiver lift fade?", "refuse"),
    ("Why is night on-time % higher than day?", "refuse"),
    ("Why are night refunds higher than day?", "refuse"),
    ("Why did Bengaluru beat Mumbai?", "refuse"),
    ("Should we shut down Gurugram?", "refuse"),
    ("How can we fix night profitability?", "refuse"),
    ("What caused the duplicate rows?", "refuse"),
    ("Why is AOV lower at night?", "refuse"),
    ("Is ₹25 the optimal delivery fee?", "refuse"),
    ("What if we charge ₹40 delivery fee?", "refuse"),
    ("Should we expand to Delhi?", "refuse"),
    ("What was the on-time % for night orders in 2025?", "refuse"),
    ("What is the night repeat rate for control vs free delivery?", "refuse"),
    ("What is the night margin per order in store SBEN00?", "refuse"),
    ("Orders between 00:00 and 01:00", "refuse"),
    ("What is Q13?", "refuse"),
    ("What is Q0?", "refuse"),
    ("'; DROP TABLE orders; --", "refuse"),
    ("Compare W9 vs W16 margin per order", "refuse"),
]


def test_stress_100_never_gives_wrong_answer(bundle):
    assert len(STRESS_100) == 100
    for q, allowed_id in STRESS_100:
        res = answer_question(q, bundle)
        if res["matched"]:
            assert allowed_id != "refuse", f"Wrongly answered '{q}' with {res['question_id']}"
            assert res["question_id"] == allowed_id, f"Matched wrong intent for '{q}': {res['question_id']} != {allowed_id}"
        else:
            assert res["message"] == "I can't answer that exactly."
            assert res["answer"] is None
            assert res["sql_query"] is None
            assert len(res["suggestions"]) <= 3
