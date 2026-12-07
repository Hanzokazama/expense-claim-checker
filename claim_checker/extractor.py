import mimetypes
import os
import time
from pathlib import Path
from typing import Any, Optional

from pydantic import ValidationError

from . import config  # noqa: F401  (loads .env)
from .redact import mask_personal_data
from .schema import Receipt

DEFAULT_MODEL = "gemini-2.5-flash"
MAX_ATTEMPTS = 2
BUSY_CODES = {429, 503}
BUSY_WAIT_SECONDS = 5

PROMPT = (
    "Read this expense receipt and fill in the fields. "
    "Use only what is written on it, and use null for anything missing. "
    "Do not guess. Write numbers as printed, without currency symbols or commas. "
    "Pick the category that fits best: meals, travel, lodging, office_supplies, "
    "software or other."
)


class ExtractionError(Exception):
    """Anything that stops us reading a receipt. The CLI and API show its message to the user."""


class MissingKeyError(ExtractionError):
    """No Gemini key in .env and none sent with the request."""


def make_gemini_client(api_key: Optional[str] = None) -> Any:
    """A Gemini client using the given key, or GEMINI_API_KEY from .env if none is given."""
    from google import genai

    key = api_key or os.environ.get("GEMINI_API_KEY")
    if not key:
        raise MissingKeyError("No Gemini API key. Add one on the page, or put GEMINI_API_KEY in .env.")
    return genai.Client(api_key=key)


def check_api_key(api_key: str, model: str = DEFAULT_MODEL) -> None:
    """Ask Google for the model's details with this key. Sends no receipt and uses no quota.

    Raises ExtractionError with Google's reason if the key doesn't work.
    """
    from google.genai import errors as genai_errors

    client = make_gemini_client(api_key)  # keep a reference: the client closes itself when freed
    try:
        client.models.get(model=model)
    except genai_errors.APIError as exc:
        raise ExtractionError(f"Google did not accept this key ({exc.code}): {exc.message}") from exc
    except Exception as exc:  # no internet, DNS, timeout
        raise ExtractionError(f"Could not reach Google to check the key: {exc}") from exc


TEXT_SUFFIXES = {".txt", ".md"}


def text_sent_to_model(data: bytes, filename: str) -> Optional[tuple[str, dict[str, int]]]:
    """For text receipts: the text exactly as Gemini receives it (personal details masked) and the counts.

    Returns None for PDFs and images, which are sent as they are.
    """
    if Path(filename).suffix.lower() not in TEXT_SUFFIXES:
        return None
    return mask_personal_data(data.decode("utf-8", errors="replace"))


class Extractor:
    def __init__(self, client: Optional[Any] = None, model: Optional[str] = None):
        self._client = client
        self.model = model or os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = make_gemini_client()
        return self._client

    def _prepare_input(self, data: bytes, filename: str) -> tuple[list[Any], dict[str, int]]:
        """Turn the file into what Gemini accepts. Text files have personal details masked first."""
        from google.genai import types

        suffix = Path(filename).suffix.lower()
        masked = text_sent_to_model(data, filename)
        if masked is not None:
            text, masked_counts = masked
            return [text], masked_counts
        mime, _ = mimetypes.guess_type(filename)
        if mime not in {"application/pdf", "image/png", "image/jpeg", "image/webp"}:
            raise ExtractionError(f"Unsupported file type: {suffix or filename}")
        return [types.Part.from_bytes(data=data, mime_type=mime)], {}

    def _ask_gemini(self, contents: list[Any], config: Any) -> Any:
        """Call Gemini. If it is busy (503) or rate limited (429), wait and try once more."""
        from google.genai import errors as genai_errors

        for attempt in range(2):
            try:
                return self.client.models.generate_content(model=self.model, contents=contents, config=config)
            except genai_errors.APIError as exc:
                if exc.code in BUSY_CODES and attempt == 0:
                    time.sleep(BUSY_WAIT_SECONDS)
                    continue
                hint = " It is busy, try again in a minute." if exc.code in BUSY_CODES else ""
                raise ExtractionError(f"Gemini request failed ({exc.code}): {exc.message}.{hint}") from exc

    def extract_bytes(self, data: bytes, filename: str) -> tuple[Receipt, dict[str, int]]:
        """Read a receipt. Returns the receipt fields and how many personal details were masked.

        If Gemini's answer doesn't fit the Receipt fields, ask once more and say what was wrong.
        """
        from google.genai import types

        contents, masked_counts = self._prepare_input(data, filename)
        gemini_config = types.GenerateContentConfig(
            system_instruction=PROMPT,
            response_mime_type="application/json",
            response_schema=Receipt,
            temperature=0,
        )
        last_error: Optional[Exception] = None
        for _ in range(MAX_ATTEMPTS):
            request = list(contents)
            if last_error is not None:
                request.append(f"Your previous answer was invalid: {last_error}. Return valid JSON for the schema.")
            response = self._ask_gemini(request, gemini_config)
            try:
                return Receipt.model_validate_json(response.text), masked_counts
            except (ValidationError, ValueError, TypeError) as exc:
                last_error = exc
        raise ExtractionError(f"Model output did not match the schema: {last_error}")
