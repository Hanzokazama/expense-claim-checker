from datetime import date

from claim_checker.policy import APPROVED, NEEDS_REVIEW, REJECTED, Policy, decide
from claim_checker.schema import LineItem, Receipt

TODAY = date(2026, 12, 7)
POLICY = Policy(
    currency_allowed=["INR"],
    auto_approve_limit=5000,
    max_age_days=30,
    category_limits={"meals": 1500, "lodging": 8000, "other": 2000},
)


def receipt(**kw):
    base = dict(
        vendor_name="Cafe",
        receipt_number="R1",
        date="2026-12-01",
        currency="INR",
        category="meals",
        line_items=[LineItem(description="Lunch", quantity=1, unit_price=1000.0, amount=1000.0)],
        subtotal=1000.0,
        tax=50.0,
        total=1050.0,
    )
    base.update(kw)
    return Receipt(**base)


def test_clean_claim_is_approved():
    d = decide(receipt(), POLICY, today=TODAY)
    assert d.status == APPROVED


def test_duplicate_is_rejected():
    d = decide(receipt(), POLICY, is_duplicate=True, today=TODAY)
    assert d.status == REJECTED
    assert "Duplicate" in d.reasons[0]


def test_over_category_limit_needs_review():
    d = decide(receipt(subtotal=1000.0, tax=600.0, total=1600.0), POLICY, today=TODAY)
    assert d.status == NEEDS_REVIEW
    assert any("category limit" in r for r in d.reasons)


def test_stale_receipt_needs_review():
    d = decide(receipt(date="2026-10-01"), POLICY, today=TODAY)
    assert d.status == NEEDS_REVIEW
    assert any("days old" in r for r in d.reasons)


def test_future_date_needs_review():
    d = decide(receipt(date="2027-01-01"), POLICY, today=TODAY)
    assert any("future" in r for r in d.reasons)


def test_wrong_currency_needs_review():
    d = decide(receipt(currency="USD"), POLICY, today=TODAY)
    assert any("not allowed" in r for r in d.reasons)


def test_arithmetic_mismatch_needs_review():
    d = decide(receipt(total=1200.0), POLICY, today=TODAY)
    assert d.status == NEEDS_REVIEW
    assert any("Subtotal + tax" in r for r in d.reasons)


def test_missing_total_and_date_need_review():
    d = decide(receipt(total=None, date=None, subtotal=None, tax=None), POLICY, today=TODAY)
    assert d.status == NEEDS_REVIEW
    assert any("Total amount is missing" in r for r in d.reasons)
    assert any("date is missing" in r for r in d.reasons)


def test_above_auto_limit_but_within_category_needs_review():
    r = receipt(
        category="lodging",
        line_items=[LineItem(description="Room", quantity=1, unit_price=6000.0, amount=6000.0)],
        subtotal=6000.0, tax=0.0, total=6000.0,
    )
    d = decide(r, POLICY, today=TODAY)
    assert d.status == NEEDS_REVIEW
    assert any("auto-approval limit" in x for x in d.reasons)


def test_every_rule_is_listed_with_its_result():
    d = decide(receipt(), POLICY, today=TODAY)
    results = {c["rule"]: c["result"] for c in d.checks}
    assert results["Not claimed before"] == "pass"
    assert results["Numbers add up"] == "pass"
    assert results["Within meals limit"] == "pass"
    assert all(c["result"] == "pass" for c in d.checks)


def test_failed_checks_match_the_reasons():
    d = decide(receipt(currency="USD", date="2026-10-01"), POLICY, today=TODAY)
    failed = [c["detail"] for c in d.checks if c["result"] == "fail"]
    assert failed == d.reasons


def test_auto_limit_is_skipped_when_already_over_category_limit():
    d = decide(receipt(subtotal=1000.0, tax=600.0, total=1600.0, line_items=[
        LineItem(description="Dinner", quantity=1, unit_price=1000.0, amount=1000.0)]), POLICY, today=TODAY)
    results = {c["rule"]: c["result"] for c in d.checks}
    assert results["Within meals limit"] == "fail"
    assert results["Within auto-approve limit"] == "skip"
