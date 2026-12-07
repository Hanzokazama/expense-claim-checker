"""Measure how often Gemini reads the made-up receipts correctly.

Runs every receipt in accuracy/receipts through the real extractor and the
policy rules, compares the result with accuracy/labels.json, and prints how
many receipts each field was right on. Nothing is written to the audit log.

    python -m accuracy.check_accuracy
"""
import argparse
import json
import time
from datetime import date
from pathlib import Path
from typing import Any

from claim_checker.extractor import ExtractionError, Extractor
from claim_checker.policy import Policy, decide
from claim_checker.schema import Receipt

HERE = Path(__file__).parent
FIELDS = [
    "vendor_name", "receipt_number", "date", "currency", "category",
    "line_item_count", "subtotal", "tax", "total", "status",
]
TEXT_FIELDS = {"vendor_name", "receipt_number"}
MONEY_FIELDS = {"subtotal", "tax", "total"}


def values_match(field: str, expected: Any, actual: Any) -> bool:
    """Decide whether the value we got counts as correct for this field.

    Text ignores case and extra spaces (but not punctuation), money allows 0.01,
    everything else must match exactly. A missing value is only right if the label is missing too.
    """
    if expected is None or actual is None:
        return expected is None and actual is None
    if field in MONEY_FIELDS:
        return abs(float(expected) - float(actual)) <= 0.01
    if field in TEXT_FIELDS:
        return " ".join(str(expected).lower().split()) == " ".join(str(actual).lower().split())
    return expected == actual


def receipt_to_fields(receipt: Receipt, status: str) -> dict[str, Any]:
    """Flatten a receipt into the same shape as one entry in labels.json."""
    fields = receipt.model_dump(exclude={"line_items"})
    fields["line_item_count"] = len(receipt.line_items)
    fields["status"] = status
    return fields


def score_receipts(extractor: Extractor, policy: Policy, labels: dict, receipts_dir: Path,
                   wait_seconds: float = 0) -> dict:
    """Check every labelled receipt. Returns per-field counts and a list of every miss."""
    today = date.fromisoformat(labels["today"])
    correct = {field: 0 for field in FIELDS}
    misses: list[dict] = []
    failed: list[str] = []

    for index, (filename, expected) in enumerate(labels["receipts"].items()):
        if index and wait_seconds:
            time.sleep(wait_seconds)  # stay under the free-tier rate limit
        data = (receipts_dir / filename).read_bytes()
        try:
            receipt, _ = extractor.extract_bytes(data, filename)
        except ExtractionError as exc:
            failed.append(f"{filename}: {exc}")
            continue
        actual = receipt_to_fields(receipt, decide(receipt, policy, today=today).status)
        for field in FIELDS:
            if values_match(field, expected[field], actual[field]):
                correct[field] += 1
            else:
                misses.append({"receipt": filename, "field": field,
                               "expected": expected[field], "got": actual[field]})

    return {"total": len(labels["receipts"]), "correct": correct, "misses": misses, "failed": failed}


def format_report(result: dict, model: str) -> str:
    """Markdown report: a table of fields, then every miss, so the numbers can be checked."""
    total = result["total"]
    lines = [f"Model: `{model}`, receipts: {total}", "", "| Field | Correct |", "|---|---|"]
    for field in FIELDS:
        right = result["correct"][field]
        lines.append(f"| {field} | {right}/{total} ({right / total:.0%}) |")
    lines += ["", "Misses:" if result["misses"] else "Misses: none"]
    for miss in result["misses"]:
        lines.append(f"- {miss['receipt']} `{miss['field']}`: expected {miss['expected']!r}, got {miss['got']!r}")
    if result["failed"]:
        lines += ["", "Could not read (counted as wrong on every field):"]
        lines += [f"- {line}" for line in result["failed"]]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Measure extraction accuracy on the labelled receipts.")
    parser.add_argument("--wait", type=float, default=4.0, help="Seconds between Gemini calls (default 4)")
    parser.add_argument("--save", default=str(HERE / "results.md"), help="Where to write the report")
    args = parser.parse_args(argv)

    labels = json.loads((HERE / "labels.json").read_text(encoding="utf-8"))
    extractor = Extractor()
    result = score_receipts(extractor, Policy.load(), labels, HERE / "receipts", args.wait)
    report = format_report(result, extractor.model)
    print(report)
    Path(args.save).write_text(report + "\n", encoding="utf-8")
    print(f"\nSaved to {args.save}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
