"""Add the receipt's numbers up again. The model can misread a digit or skip a row."""
from .schema import Receipt

TOLERANCE = 0.01


def number_checks(receipt: Receipt) -> list[dict]:
    """Every arithmetic check, passed or not, with both numbers. The web page shows these.

    Each check: {"kind": "line" | "subtotal" | "total", "label", "computed", "printed", "ok"}
    """
    checks: list[dict] = []
    items_sum = round(sum(item.amount for item in receipt.line_items), 2)

    for item in receipt.line_items:
        computed = round(item.quantity * item.unit_price, 2)
        checks.append({
            "kind": "line", "label": item.description,
            "computed": computed, "printed": item.amount,
            "ok": abs(computed - item.amount) <= TOLERANCE,
        })

    if receipt.subtotal is not None:
        checks.append({
            "kind": "subtotal", "label": "Line items add up to the subtotal",
            "computed": items_sum, "printed": receipt.subtotal,
            "ok": abs(items_sum - receipt.subtotal) <= TOLERANCE,
        })

    if receipt.total is not None:
        base = receipt.subtotal if receipt.subtotal is not None else items_sum
        computed_total = round(base + (receipt.tax or 0.0), 2)
        checks.append({
            "kind": "total", "label": "Subtotal + tax gives the total",
            "computed": computed_total, "printed": receipt.total,
            "ok": abs(computed_total - receipt.total) <= TOLERANCE,
        })

    return checks


def check_totals(receipt: Receipt) -> list[str]:
    """Return a list of problems with the numbers. An empty list means they add up."""
    messages = {
        "line": "Line '{label}': qty x price = {computed}, amount is {printed}.",
        "subtotal": "Line items add up to {computed}, but subtotal is {printed}.",
        "total": "Subtotal + tax = {computed}, but total is {printed}.",
    }
    return [messages[check["kind"]].format(**check) for check in number_checks(receipt) if not check["ok"]]
