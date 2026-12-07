Model: `gemini-2.5-flash`, receipts: 12

| Field | Correct |
|---|---|
| vendor_name | 12/12 (100%) |
| receipt_number | 11/12 (92%) |
| date | 12/12 (100%) |
| currency | 12/12 (100%) |
| category | 12/12 (100%) |
| line_item_count | 12/12 (100%) |
| subtotal | 12/12 (100%) |
| tax | 12/12 (100%) |
| total | 12/12 (100%) |
| status | 12/12 (100%) |

Misses:
- r12_fuel_slip.txt `receipt_number`: expected 'TXN 448812', got '448812'
