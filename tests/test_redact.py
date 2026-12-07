from claim_checker.redact import mask_personal_data


def test_email_phone_and_valid_card_are_masked():
    text = "Mail ravi@example.com call 9876543210 card 4111 1111 1111 1111"
    out, counts = mask_personal_data(text)
    assert "ravi@example.com" not in out
    assert "9876543210" not in out
    assert "4111" not in out
    assert counts == {"email": 1, "phone": 1, "card": 1}


def test_amounts_and_invoice_numbers_are_untouched():
    text = "Invoice SOS-2026-0417 total 5463.40 GST 833.40 qty 10"
    out, counts = mask_personal_data(text)
    assert out == text
    assert sum(counts.values()) == 0


def test_long_number_that_fails_luhn_is_not_masked_as_card():
    out, counts = mask_personal_data("ref 1234567890123456")
    assert counts["card"] == 0


def test_long_text_without_an_email_is_masked_quickly():
    # The old email pattern took quadratic time here (32,000 letters took about 7 seconds).
    import time
    start = time.perf_counter()
    out, counts = mask_personal_data("a" * 200_000)
    assert time.perf_counter() - start < 1.0
    assert counts["email"] == 0 and out == "a" * 200_000


def test_back_to_back_emails_are_both_masked():
    out, counts = mask_personal_data("x@y.z+w@v.u and x.y+z@a-b.co.in")
    assert out == "[EMAIL][EMAIL] and [EMAIL]"
    assert counts["email"] == 3
