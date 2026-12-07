"""Runs the steps for one claim: read the receipt, decide, write to the log."""
from dataclasses import dataclass
from datetime import date
from typing import Optional

from .audit import AuditLog, hash_file_bytes, new_claim_id
from .extractor import Extractor, text_sent_to_model
from .policy import Decision, Policy, decide, make_duplicate_key
from .schema import Receipt
from .validate import number_checks


@dataclass
class ClaimResult:
    receipt: Receipt
    decision: Decision
    masked_counts: dict[str, int]
    claim_id: str = ""
    sent_text: Optional[str] = None  # text receipts only: exactly what Gemini was given

    def to_dict(self) -> dict:
        """The shape returned by both the command line and the web API."""
        return {
            "claim_id": self.claim_id,
            "status": self.decision.status,
            "reasons": self.decision.reasons,
            "receipt": self.receipt.model_dump(),
            "personal_data_masked": self.masked_counts,
            "checks": self.decision.checks,
            "number_checks": number_checks(self.receipt),
            "sent_text": self.sent_text,
        }


def process_claim(
    data: bytes,
    filename: str,
    employee_id: str,
    extractor: Extractor,
    policy: Policy,
    audit_log: AuditLog,
    today: Optional[date] = None,
) -> ClaimResult:
    receipt, masked_counts = extractor.extract_bytes(data, filename)
    duplicate_key = make_duplicate_key(receipt)
    decision = decide(receipt, policy, is_duplicate=audit_log.has_claim(duplicate_key), today=today)
    claim_id = new_claim_id()
    audit_log.add_entry(
        type="claim",
        claim_id=claim_id,
        employee_id=employee_id,
        source_sha256=hash_file_bytes(data),
        key=duplicate_key,
        status=decision.status,
        reasons=decision.reasons,
        checks=decision.checks,
        receipt=receipt.model_dump(),
        personal_data_masked=masked_counts,
        model=extractor.model,
    )
    masked = text_sent_to_model(data, filename)
    return ClaimResult(receipt, decision, masked_counts, claim_id, masked[0] if masked else None)
