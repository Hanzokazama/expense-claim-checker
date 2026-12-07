"""Hide personal details in receipt text before it is sent to Gemini.

This only works on text files. PDFs and images are sent unchanged.
"""
import re

# Matches either a whole email (group 1) or a whole run of local-part characters.
# Consuming non-email runs in one step keeps this linear: a plain email pattern
# retries from every position inside a long run and takes quadratic time.
EMAIL_OR_RUN = re.compile(r"([\w.+-]+@[\w-]+\.[\w.-]+)|[\w.+-]+")
PHONE_PATTERN = re.compile(r"(?<![\w.])(?:\+\d{1,3}[\s-]?)?\d{10}(?![\w.])")
CARD_PATTERN = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")


def passes_card_checksum(number: str) -> bool:
    """Luhn check. Real card numbers pass it; most random long numbers don't."""
    digits = [int(c) for c in number if c.isdigit()]
    total = 0
    for position, digit in enumerate(reversed(digits)):
        if position % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def mask_personal_data(text: str) -> tuple[str, dict[str, int]]:
    """Replace emails, phone numbers and card numbers. Returns the new text and how many of each were hidden."""
    counts = {"email": 0, "phone": 0, "card": 0}

    def mask_card(match: re.Match) -> str:
        # Only mask numbers that pass the card checksum, so ordinary long
        # numbers (order ids, reference numbers) are left alone.
        if passes_card_checksum(match.group()):
            counts["card"] += 1
            return "[CARD]"
        return match.group()

    def mask_email(match: re.Match) -> str:
        if match.group(1):
            counts["email"] += 1
            return "[EMAIL]"
        return match.group(0)

    text = CARD_PATTERN.sub(mask_card, text)
    text = EMAIL_OR_RUN.sub(mask_email, text)
    text, counts["phone"] = PHONE_PATTERN.subn("[PHONE]", text)
    return text, counts
