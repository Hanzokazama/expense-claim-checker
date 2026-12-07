import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import config
from .audit import AuditLog
from .extractor import ExtractionError, Extractor
from .pipeline import process_claim
from .policy import Policy


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Check an expense receipt against the claim policy.")
    parser.add_argument("file", help=".txt, .pdf, .png, .jpg or .webp receipt")
    parser.add_argument("--employee", required=True, help="Employee ID, e.g. E102")
    parser.add_argument("--policy", default=config.POLICY_PATH)
    parser.add_argument("--audit-log", default=config.AUDIT_LOG_PATH)
    parser.add_argument("--today", help="Override today's date (YYYY-MM-DD) for repeatable demos")
    args = parser.parse_args(argv)

    path = Path(args.file)
    try:
        result = process_claim(
            path.read_bytes(), path.name, args.employee,
            Extractor(), Policy.load(args.policy), AuditLog(args.audit_log),
            today=date.fromisoformat(args.today) if args.today else None,
        )
    except ExtractionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
