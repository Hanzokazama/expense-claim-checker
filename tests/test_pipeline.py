import json
from datetime import date
from types import SimpleNamespace

from claim_checker.audit import AuditLog
from claim_checker.extractor import Extractor
from claim_checker.pipeline import process_claim
from claim_checker.policy import Policy

TODAY = date(2026, 12, 7)
POLICY = Policy(["INR"], 5000, 30, {"meals": 1500, "other": 2000})

RECEIPT = {
    "vendor_name": "Annapoorna Restaurant",
    "receipt_number": "AR-55012",
    "date": "2026-12-01",
    "currency": "INR",
    "category": "meals",
    "line_items": [{"description": "Meals", "quantity": 2, "unit_price": 350.0, "amount": 700.0}],
    "subtotal": 700.0,
    "tax": 35.0,
    "total": 735.0,
}


class FakeClient:
    def __init__(self):
        self.seen_contents = []
        self.models = SimpleNamespace(generate_content=self._gen)

    def _gen(self, model, contents, config):
        self.seen_contents.append(contents)
        return SimpleNamespace(text=json.dumps(RECEIPT))


def run(tmp_path, client, text=b"bill", employee="E1"):
    return process_claim(
        text, "bill.txt", employee, Extractor(client=client), POLICY,
        AuditLog(str(tmp_path / "audit.jsonl")), today=TODAY,
    )


def test_clean_claim_is_approved_and_audited(tmp_path):
    result = run(tmp_path, FakeClient())
    assert result.decision.status == "approved"
    lines = (tmp_path / "audit.jsonl").read_text().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["employee_id"] == "E1"
    assert entry["status"] == "approved"
    assert len(entry["source_sha256"]) == 64


def test_second_submission_is_rejected_as_duplicate(tmp_path):
    client = FakeClient()
    run(tmp_path, client)
    second = run(tmp_path, client, employee="E2")
    assert second.decision.status == "rejected"
    assert "Duplicate" in second.decision.reasons[0]


def test_personal_data_never_reaches_the_model(tmp_path):
    client = FakeClient()
    result = run(tmp_path, client, text=b"Bill for ravi@example.com phone 9876543210")
    sent = client.seen_contents[0][0]
    assert "ravi@example.com" not in sent and "9876543210" not in sent
    assert result.masked_counts["email"] == 1 and result.masked_counts["phone"] == 1


def _api_error(code):
    from google.genai import errors
    return errors.APIError(code, {"error": {"code": code, "message": "test", "status": "X"}})


class FailingClient(FakeClient):
    """Raises the given API errors first, then behaves like FakeClient."""

    def __init__(self, *errors):
        super().__init__()
        self.errors = list(errors)

    def _gen(self, model, contents, config):
        if self.errors:
            self.seen_contents.append(contents)
            raise self.errors.pop(0)
        return super()._gen(model, contents, config)


def test_busy_model_is_retried_once_then_gives_a_clean_error(tmp_path, monkeypatch):
    import pytest
    from claim_checker.extractor import ExtractionError

    monkeypatch.setattr("claim_checker.extractor.BUSY_WAIT_SECONDS", 0)
    assert run(tmp_path, FailingClient(_api_error(503))).decision.status == "approved"

    client = FailingClient(_api_error(503), _api_error(503))
    with pytest.raises(ExtractionError, match="try again"):
        run(tmp_path, client, text=b"other bill")
    assert len(client.seen_contents) == 2
    # only the first, successful claim is in the log
    assert len((tmp_path / "audit.jsonl").read_text().splitlines()) == 1


def test_result_includes_checks_and_the_text_gemini_saw(tmp_path):
    result = run(tmp_path, FakeClient(), text=b"Bill for ravi@example.com")
    output = result.to_dict()
    assert output["sent_text"] == "Bill for [EMAIL]"
    assert any(c["rule"] == "Numbers add up" for c in output["checks"])
    assert output["number_checks"] and all("computed" in c for c in output["number_checks"])
