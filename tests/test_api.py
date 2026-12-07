from types import SimpleNamespace

from fastapi.testclient import TestClient

from claim_checker import api
from claim_checker.audit import AuditLog
from claim_checker.policy import Decision
from claim_checker.pipeline import ClaimResult
from claim_checker.schema import Receipt


def test_health():
    assert TestClient(api.app).get("/health").json() == {"status": "ok"}


def test_submit_claim_returns_decision(monkeypatch):
    receipt = Receipt(vendor_name="X", category="other", line_items=[])

    def fake_process(*args, **kwargs):
        return ClaimResult(receipt, Decision("needs_review", ["because"]), {"email": 0})

    monkeypatch.setattr(api, "process_claim", fake_process)
    resp = TestClient(api.app).post(
        "/claims", data={"employee_id": "E1"}, files={"file": ("a.txt", b"hi")}
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "needs_review"
    assert resp.json()["reasons"] == ["because"]


def test_page_is_served():
    resp = TestClient(api.app).get("/")
    assert resp.status_code == 200
    assert "Expense Claim Checker" in resp.text


def logged_receipt(vendor_name):
    """A receipt in the shape the pipeline writes to the log."""
    return Receipt(vendor_name=vendor_name, category="other", line_items=[], total=100.0).model_dump()


def test_review_flow(tmp_path, monkeypatch):
    log = AuditLog(str(tmp_path / "audit.jsonl"))
    log.add_entry(type="claim", claim_id="c1", employee_id="E1", key="k1", status="needs_review",
                  reasons=["over limit"], receipt=logged_receipt("X"))
    log.add_entry(type="claim", claim_id="c2", employee_id="E1", key="k2", status="approved",
                  reasons=[], receipt=logged_receipt("Y"))
    monkeypatch.setattr(api, "audit_log", log)
    client = TestClient(api.app)

    waiting = client.get("/reviews").json()
    assert [c["claim_id"] for c in waiting] == ["c1"]  # approved claims are not in the queue

    assert client.post("/reviews/c1", json={"status": "maybe", "reviewer": "Asha"}).status_code == 400
    assert client.post("/reviews/c1", json={"status": "approved", "reviewer": " "}).status_code == 422
    ok = client.post("/reviews/c1", json={"status": "approved", "reviewer": "Asha", "note": "client dinner"})
    assert ok.status_code == 200

    assert client.get("/reviews").json() == []
    assert client.post("/reviews/c1", json={"status": "rejected", "reviewer": "Asha"}).status_code == 400
    review = log.read_entries()[-1]
    assert review["type"] == "review" and review["reviewer"] == "Asha" and review["status"] == "approved"


def test_policy_and_samples_endpoints():
    client = TestClient(api.app)
    assert "category_limits" in client.get("/policy").json()
    names = client.get("/samples").json()
    assert "receipt_meal_ok.txt" in names
    assert "ANNAPOORNA" in client.get("/samples/receipt_meal_ok.txt").text
    # names outside the list are refused, including attempts to leave the folder
    assert client.get("/samples/..%2Fpolicy.json").status_code == 404
    assert client.get("/samples/policy.json").status_code == 404


def test_history_shows_final_status_after_review(tmp_path, monkeypatch):
    log = AuditLog(str(tmp_path / "audit.jsonl"))
    log.add_entry(type="claim", claim_id="c1", employee_id="E1", key="k1", status="needs_review",
                  reasons=["over limit"], receipt={"vendor_name": "X", "total": 9000.0, "currency": "INR"})
    log.add_review("c1", "rejected", "Asha", "personal trip")
    monkeypatch.setattr(api, "audit_log", log)
    history = TestClient(api.app).get("/claims").json()
    assert history[0]["rules_status"] == "needs_review"
    assert history[0]["final_status"] == "rejected"
    assert history[0]["reviewer"] == "Asha"


def test_simulate_changes_decision_without_logging(tmp_path, monkeypatch):
    log = AuditLog(str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(api, "audit_log", log)
    receipt = Receipt(vendor_name="Hotel", category="lodging", date="2026-12-01", currency="INR",
                      line_items=[{"description": "Room", "quantity": 1, "unit_price": 6000, "amount": 6000}],
                      subtotal=6000, tax=0, total=6000).model_dump()
    policy = {"currency_allowed": ["INR"], "auto_approve_limit": 5000, "max_age_days": 3650,
              "category_limits": {"lodging": 8000, "other": 2000}}
    client = TestClient(api.app)
    held = client.post("/simulate", json={"receipt": receipt, "policy": policy}).json()
    assert held["status"] == "needs_review"
    policy["auto_approve_limit"] = 7000
    approved = client.post("/simulate", json={"receipt": receipt, "policy": policy}).json()
    assert approved["status"] == "approved"
    assert all(c["ok"] for c in approved["number_checks"])
    assert log.read_entries() == []  # what-if never writes to the log


def test_claim_detail(tmp_path, monkeypatch):
    log = AuditLog(str(tmp_path / "audit.jsonl"))
    log.add_entry(type="claim", claim_id="c9", employee_id="E1", key="k", status="needs_review",
                  reasons=["x"], receipt=logged_receipt("Z"))
    monkeypatch.setattr(api, "audit_log", log)
    client = TestClient(api.app)
    detail = client.get("/claims/c9").json()
    assert detail["claim"]["claim_id"] == "c9" and detail["review"] is None
    assert client.get("/claims/nope").status_code == 404


def test_setup_reports_whether_env_has_a_key(monkeypatch):
    client = TestClient(api.app)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert client.get("/setup").json()["server_key"] is False
    monkeypatch.setenv("GEMINI_API_KEY", "from-env")
    assert client.get("/setup").json()["server_key"] is True


def test_setup_check_reports_bad_keys(monkeypatch):
    def fake_check(key, model):
        if key != "good-key":
            raise api.ExtractionError("Google did not accept this key (400): API key not valid.")

    monkeypatch.setattr(api, "check_api_key", fake_check)
    client = TestClient(api.app)
    assert client.post("/setup/check", json={"api_key": " good-key "}).json()["ok"] is True
    bad = client.post("/setup/check", json={"api_key": "nope"})
    assert bad.status_code == 400 and "not valid" in bad.json()["detail"]
    assert client.post("/setup/check", json={"api_key": "  "}).status_code == 422


def test_key_from_page_is_used_and_never_logged(tmp_path, monkeypatch):
    receipt = Receipt(vendor_name="Cafe", currency="INR", category="meals", date="2026-12-01",
                      line_items=[], total=100.0)
    gemini = SimpleNamespace(models=SimpleNamespace(
        generate_content=lambda model, contents, config: SimpleNamespace(text=receipt.model_dump_json())))
    keys_used = []

    def fake_make_client(key=None):
        keys_used.append(key)
        return gemini

    log = AuditLog(str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(api, "make_gemini_client", fake_make_client)
    monkeypatch.setattr(api, "audit_log", log)
    resp = TestClient(api.app).post(
        "/claims", data={"employee_id": "E1"}, files={"file": ("a.txt", b"Cafe 100")},
        headers={"X-Gemini-Key": "page-key-123"},
    )
    assert resp.status_code == 200
    assert keys_used == ["page-key-123"]
    assert "page-key-123" not in (tmp_path / "audit.jsonl").read_text()


def test_missing_key_returns_401(monkeypatch):
    def no_key(*args, **kwargs):
        raise api.MissingKeyError("No Gemini API key.")

    monkeypatch.setattr(api, "process_claim", no_key)
    resp = TestClient(api.app).post("/claims", data={"employee_id": "E1"}, files={"file": ("a.txt", b"hi")})
    assert resp.status_code == 401


def test_oversized_upload_is_refused(monkeypatch):
    monkeypatch.setattr(api, "MAX_BYTES", 10)
    resp = TestClient(api.app).post("/claims", data={"employee_id": "E1"}, files={"file": ("a.txt", b"x" * 11)})
    assert resp.status_code == 413


def test_overlong_text_fields_are_refused(tmp_path, monkeypatch):
    client = TestClient(api.app)
    long_id = client.post("/claims", data={"employee_id": "E" * 65}, files={"file": ("a.txt", b"hi")})
    assert long_id.status_code == 422
    log = AuditLog(str(tmp_path / "audit.jsonl"))
    log.add_entry(type="claim", claim_id="c1", employee_id="E1", key="k1", status="needs_review",
                  reasons=["over limit"], receipt=logged_receipt("X"))
    monkeypatch.setattr(api, "audit_log", log)
    assert client.post("/reviews/c1", json={"status": "approved", "reviewer": "A" * 81}).status_code == 422
    assert client.post("/reviews/c1", json={"status": "approved", "reviewer": "Asha", "note": "n" * 501}).status_code == 422
