"""A simple append-only log of every decision. Also used to spot duplicate claims.

Two kinds of line go in the log:
- a claim:  what was read from the receipt and what the rules decided
- a review: a person's approve/reject on a claim that was held for review

Lines are only ever added, never changed, so the history stays complete.
"""
import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .config import AUDIT_LOG_PATH


def hash_file_bytes(data: bytes) -> str:
    """Fingerprint of the uploaded file, so the log can prove which file was checked."""
    return hashlib.sha256(data).hexdigest()


def new_claim_id() -> str:
    return uuid.uuid4().hex[:12]


class AuditLog:
    def __init__(self, path: str = AUDIT_LOG_PATH):
        self.path = Path(path)

    def read_entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def has_claim(self, duplicate_key: str) -> bool:
        """True if this receipt was already claimed (claims the rules rejected don't count)."""
        return any(
            entry.get("key") == duplicate_key and entry["status"] != "rejected"
            for entry in self.read_entries()
        )

    def add_entry(self, **fields) -> dict:
        entry = {"timestamp": datetime.now(timezone.utc).isoformat(), **fields}
        with self.path.open("a", encoding="utf-8") as log_file:
            log_file.write(json.dumps(entry) + "\n")
        return entry

    def claims_waiting_for_review(self) -> list[dict]:
        """Claims the rules held for review that nobody has approved or rejected yet. Oldest first."""
        entries = self.read_entries()
        reviewed = {entry["claim_id"] for entry in entries if entry.get("type") == "review"}
        return [
            entry for entry in entries
            if entry.get("type", "claim") == "claim"
            and entry["status"] == "needs_review"
            and entry.get("claim_id") not in reviewed
        ]

    def claim_history(self) -> list[dict]:
        """Every claim, newest first, with the reviewer's decision attached if there is one."""
        entries = self.read_entries()
        reviews = {entry["claim_id"]: entry for entry in entries if entry.get("type") == "review"}
        history = []
        for entry in entries:
            if entry.get("type", "claim") != "claim":
                continue
            review = reviews.get(entry.get("claim_id"))
            history.append({
                "claim_id": entry.get("claim_id"),
                "submitted": entry["timestamp"],
                "employee_id": entry["employee_id"],
                "vendor_name": entry["receipt"].get("vendor_name"),
                "total": entry["receipt"].get("total"),
                "currency": entry["receipt"].get("currency"),
                "rules_status": entry["status"],
                "final_status": review["status"] if review else entry["status"],
                "reviewer": review["reviewer"] if review else None,
                "review_note": review["note"] if review else None,
            })
        return list(reversed(history))

    def claim_detail(self, claim_id: str) -> Optional[dict]:
        """One claim's full log line plus its review (or None if not reviewed)."""
        entries = self.read_entries()
        claim = next((e for e in entries if e.get("type", "claim") == "claim" and e.get("claim_id") == claim_id), None)
        if claim is None:
            return None
        review = next((e for e in entries if e.get("type") == "review" and e.get("claim_id") == claim_id), None)
        return {"claim": claim, "review": review}

    def add_review(self, claim_id: str, status: str, reviewer: str, note: str = "") -> dict:
        """Record a person's decision on a held claim."""
        if status not in {"approved", "rejected"}:
            raise ValueError("A review must be 'approved' or 'rejected'.")
        if not any(entry.get("claim_id") == claim_id for entry in self.claims_waiting_for_review()):
            raise ValueError(f"Claim {claim_id} is not waiting for review.")
        return self.add_entry(type="review", claim_id=claim_id, status=status,
                              reviewer=reviewer, note=note)
