"""Claim rules. The decision comes from these checks, not from the model.

Each decision lists the rules that applied, so a reviewer can see why a claim
was approved, held for review or rejected.
"""
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional

from .config import POLICY_PATH
from .schema import Receipt
from .validate import check_totals

APPROVED, NEEDS_REVIEW, REJECTED = "approved", "needs_review", "rejected"


@dataclass
class Policy:
    currency_allowed: list[str]
    auto_approve_limit: float
    max_age_days: int
    category_limits: dict[str, float]

    @classmethod
    def load(cls, path: str = POLICY_PATH) -> "Policy":
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))


@dataclass
class Decision:
    status: str
    reasons: list[str] = field(default_factory=list)
    # Every rule that was looked at: {"rule", "result": "pass" | "fail" | "skip", "detail"}
    checks: list[dict] = field(default_factory=list)


def make_duplicate_key(receipt: Receipt) -> str:
    """Vendor + receipt number (or date) + total. Two claims with the same key are the same expense."""
    receipt_id = receipt.receipt_number or receipt.date or ""
    return f"{receipt.vendor_name.strip().lower()}|{receipt_id.strip().lower()}|{receipt.total}"


class _Checks:
    """Collects each rule's result. Failed details become the decision's reasons."""

    def __init__(self):
        self.items: list[dict] = []
        self.reasons: list[str] = []

    def passed(self, rule: str, detail: str) -> None:
        self.items.append({"rule": rule, "result": "pass", "detail": detail})

    def failed(self, rule: str, *reasons: str) -> None:
        self.items.append({"rule": rule, "result": "fail", "detail": " ".join(reasons)})
        self.reasons.extend(reasons)

    def skipped(self, rule: str, detail: str) -> None:
        self.items.append({"rule": rule, "result": "skip", "detail": detail})


def decide(
    receipt: Receipt,
    policy: Policy,
    is_duplicate: bool = False,
    today: Optional[date] = None,
) -> Decision:
    today = today or date.today()
    checks = _Checks()

    if is_duplicate:
        checks.failed("Not claimed before", "Duplicate claim: same vendor, receipt and total already submitted.")
        checks.skipped("Other rules", "Not checked: a duplicate is rejected straight away.")
        return Decision(REJECTED, checks.reasons, checks.items)
    checks.passed("Not claimed before", "No earlier claim with this vendor, receipt and total.")

    problems = check_totals(receipt)
    if problems:
        checks.failed("Numbers add up", *problems)
    else:
        checks.passed("Numbers add up", "Line amounts, subtotal, tax and total agree.")

    if receipt.total is None:
        checks.failed("Total present", "Total amount is missing.")
    else:
        checks.passed("Total present", f"Total is {receipt.total}.")

    allowed = ", ".join(policy.currency_allowed)
    if receipt.currency is None:
        checks.failed("Currency allowed", "Currency is missing.")
    elif receipt.currency.upper() not in policy.currency_allowed:
        checks.failed("Currency allowed", f"Currency {receipt.currency} is not allowed (allowed: {allowed}).")
    else:
        checks.passed("Currency allowed", f"{receipt.currency} is allowed.")

    age_rule = f"Dated within {policy.max_age_days} days"
    if receipt.date is None:
        checks.failed(age_rule, "Receipt date is missing.")
    else:
        try:
            age = (today - date.fromisoformat(receipt.date)).days
            if age < 0:
                checks.failed(age_rule, "Receipt date is in the future.")
            elif age > policy.max_age_days:
                checks.failed(age_rule, f"Receipt is {age} days old (limit {policy.max_age_days}).")
            else:
                checks.passed(age_rule, f"{age} days old.")
        except ValueError:
            checks.failed(age_rule, f"Receipt date '{receipt.date}' is not a valid date.")

    limit = policy.category_limits.get(receipt.category, policy.category_limits.get("other", 0))
    category_rule = f"Within {receipt.category} limit"
    auto_rule = "Within auto-approve limit"
    if receipt.total is None:
        checks.skipped(category_rule, "No total to compare.")
        checks.skipped(auto_rule, "No total to compare.")
    elif receipt.total > limit:
        checks.failed(category_rule, f"{receipt.category} claim of {receipt.total} is over the {limit} category limit.")
        checks.skipped(auto_rule, "Already over the category limit.")
    else:
        checks.passed(category_rule, f"{receipt.total} is within {limit}.")
        if receipt.total > policy.auto_approve_limit:
            checks.failed(auto_rule, f"Amount {receipt.total} is above the auto-approval limit of {policy.auto_approve_limit}.")
        else:
            checks.passed(auto_rule, f"{receipt.total} is within {policy.auto_approve_limit}.")

    if checks.reasons:
        return Decision(NEEDS_REVIEW, checks.reasons, checks.items)
    return Decision(APPROVED, ["All policy checks passed."], checks.items)
