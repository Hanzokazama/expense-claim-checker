import os

from dotenv import load_dotenv

load_dotenv()

POLICY_PATH = os.getenv("POLICY_PATH", "policy.json")
AUDIT_LOG_PATH = os.getenv("AUDIT_LOG_PATH", "audit_log.jsonl")
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "10"))
# Public demo: the page warns that the log is shared and wiped on restart
DEMO_MODE = os.getenv("DEMO_MODE") == "1"
