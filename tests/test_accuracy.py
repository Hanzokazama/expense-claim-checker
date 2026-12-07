import json
from pathlib import Path
from types import SimpleNamespace

from accuracy.check_accuracy import FIELDS, format_report, score_receipts
from claim_checker.extractor import Extractor
from claim_checker.policy import Policy

ACCURACY_DIR = Path(__file__).parent.parent / "accuracy"
LABELS = json.loads((ACCURACY_DIR / "labels.json").read_text(encoding="utf-8"))


class LabelClient:
    """Pretends to be Gemini and answers with the correct fields from labels.json."""

    def __init__(self):
        self.models = SimpleNamespace(generate_content=self._gen)
        self.answers = iter(LABELS["receipts"].values())

    def _gen(self, model, contents, config):
        label = next(self.answers)
        n = label["line_item_count"]
        receipt = {k: label[k] for k in ("vendor_name", "receipt_number", "date", "currency",
                                         "category", "subtotal", "tax", "total")}
        # first line carries the whole amount, the rest are zero, so the totals still add up
        base = label["subtotal"] if label["subtotal"] is not None else label["total"] - (label["tax"] or 0)
        amounts = [base] + [0.0] * (n - 1)
        receipt["line_items"] = [{"description": f"item {i}", "quantity": 1, "unit_price": a, "amount": a}
                                 for i, a in enumerate(amounts)]
        return SimpleNamespace(text=json.dumps(receipt))


def test_every_label_has_a_receipt_file_and_all_fields():
    for filename, label in LABELS["receipts"].items():
        assert (ACCURACY_DIR / "receipts" / filename).exists(), filename
        assert set(FIELDS) <= set(label), filename


def test_perfect_answers_score_full_marks():
    result = score_receipts(Extractor(client=LabelClient()), Policy.load(), LABELS, ACCURACY_DIR / "receipts")
    assert result["failed"] == []
    assert result["misses"] == []
    assert "Field" in format_report(result, "test-model")
