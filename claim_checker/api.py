import os
from dataclasses import asdict
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from . import config
from .audit import AuditLog
from .extractor import ExtractionError, Extractor, MissingKeyError, check_api_key, make_gemini_client
from .pipeline import process_claim
from .policy import Policy, decide
from .schema import Receipt
from .validate import number_checks

app = FastAPI(title="Expense Claim Checker")
extractor = Extractor()
policy = Policy.load()
audit_log = AuditLog()
MAX_BYTES = config.MAX_UPLOAD_MB * 1024 * 1024
PAGE = Path(__file__).parent / "static" / "index.html"
SAMPLES_DIR = Path(__file__).parent.parent / "samples"


class PolicyInput(BaseModel):
    currency_allowed: list[str]
    auto_approve_limit: float
    max_age_days: int
    category_limits: dict[str, float]


class SimulateRequest(BaseModel):
    receipt: Receipt
    policy: PolicyInput


class KeyCheck(BaseModel):
    api_key: str


class Review(BaseModel):
    status: str  # "approved" or "rejected"
    reviewer: str = Field(max_length=80)
    note: str = Field("", max_length=500)


@app.get("/", include_in_schema=False)
def page():
    return FileResponse(PAGE)


@app.get("/health")
def health():
    return {"status": "ok"}


def extractor_for(api_key: Optional[str]) -> Extractor:
    """The shared extractor (key from .env), or a new one using the key the page sent.

    A key from the page is used for this one request only. It is never stored or logged.
    """
    if not api_key:
        return extractor
    return Extractor(client=make_gemini_client(api_key.strip()), model=extractor.model)


@app.get("/setup")
def setup_status():
    """Tells the page whether a key is already set in .env, so it knows to ask for one."""
    return {"server_key": bool(os.environ.get("GEMINI_API_KEY")), "model": extractor.model, "demo": config.DEMO_MODE}


@app.post("/setup/check")
def check_key(body: KeyCheck):
    key = body.api_key.strip()
    if not key:
        raise HTTPException(422, "Paste a key first.")
    try:
        check_api_key(key, extractor.model)
    except ExtractionError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, "model": extractor.model}


@app.get("/policy")
def show_policy():
    return asdict(policy)


@app.get("/samples")
def list_samples():
    return sorted(path.name for path in SAMPLES_DIR.glob("*.txt"))


@app.get("/samples/{name}", response_class=PlainTextResponse)
def get_sample(name: str):
    # Only names from the list above, so nobody can ask for files outside samples/
    if name not in list_samples():
        raise HTTPException(404, "No such sample.")
    return (SAMPLES_DIR / name).read_text(encoding="utf-8")


@app.get("/claims")
def list_claims():
    return audit_log.claim_history()


@app.get("/claims/{claim_id}")
def claim_detail(claim_id: str):
    detail = audit_log.claim_detail(claim_id)
    if detail is None:
        raise HTTPException(404, "No such claim.")
    return detail


@app.post("/simulate")
def simulate(request: SimulateRequest):
    """Run the rules on an already-read receipt with a different policy.

    No Gemini call and nothing written to the log. It shows that the decision
    comes only from the rules.
    """
    what_if = Policy(**request.policy.model_dump())
    decision = decide(request.receipt, what_if)
    return {"status": decision.status, "reasons": decision.reasons, "checks": decision.checks,
            "number_checks": number_checks(request.receipt)}


@app.post("/claims")
def submit_claim(
    # Plain def: FastAPI runs it in a worker thread, so a slow Gemini call doesn't block other requests.
    employee_id: str = Form(..., max_length=64),
    file: UploadFile = File(...),
    x_gemini_key: Optional[str] = Header(None),
):
    data = file.file.read(MAX_BYTES + 1)  # never hold more than the limit in memory
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"File is larger than {config.MAX_UPLOAD_MB} MB.")
    try:
        result = process_claim(
            data, file.filename or "upload.txt", employee_id, extractor_for(x_gemini_key), policy, audit_log
        )
    except MissingKeyError as exc:
        raise HTTPException(401, str(exc))
    except ExtractionError as exc:
        raise HTTPException(422, str(exc))
    return result.to_dict()


@app.get("/reviews")
def list_claims_waiting_for_review():
    return [
        {
            "claim_id": entry["claim_id"],
            "employee_id": entry["employee_id"],
            "submitted": entry["timestamp"],
            "reasons": entry["reasons"],
            "checks": entry.get("checks", []),
            "number_checks": number_checks(Receipt.model_validate(entry["receipt"])),
            "receipt": entry["receipt"],
        }
        for entry in audit_log.claims_waiting_for_review()
    ]


@app.post("/reviews/{claim_id}")
def review_claim(claim_id: str, review: Review):
    if not review.reviewer.strip():
        raise HTTPException(422, "Reviewer name is required.")
    try:
        return audit_log.add_review(claim_id, review.status, review.reviewer.strip(), review.note.strip())
    except ValueError as exc:
        raise HTTPException(400, str(exc))
