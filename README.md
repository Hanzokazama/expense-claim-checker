# Expense Claim Checker

A small Python tool that checks an expense receipt against a claim policy and decides whether to **approve** it, **hold it for review** or **reject** it. Every decision comes with the reasons, and everything is written to a log.

It is built on my invoice extractor. Google Gemini reads the receipt. The decision is made by plain rules in code that anyone can read and change, not by the model.

**Live demo:** https://expense-claim-checker.onrender.com

It runs on a free server, so the first visit after a quiet spell can take about a minute. You need your own Gemini API key; the page shows how to get a free one. Use the samples or made-up receipts.

## What it does

- Reads `.txt`, `.pdf`, `.png`, `.jpg` and `.webp` receipts and works out vendor, date, items, totals and category
- Hides emails, phone numbers and card numbers in text receipts before they are sent to Gemini
- Checks the numbers add up
- Applies the rules in `policy.json` and returns a decision with reasons
- Rejects duplicate claims
- Keeps a log of every decision, and lets a reviewer approve or reject held claims
- Shows every rule as pass, fail or skip, so you can see why a decision was made
- Lets you change the limits and see how a past claim would come out, without calling Gemini
- Works from the command line, as a small web API or as a web page

## How it works

```
receipt -> hide personal details (text only) -> Gemini reads it -> check the numbers
        -> apply policy rules -> approved / needs review / rejected + reasons -> log
```

The rules (`claim_checker/policy.py`):

| Situation | Result |
|---|---|
| Same vendor, receipt number and total already claimed | rejected |
| Numbers don't add up | needs review |
| Total, date or currency missing | needs review |
| Currency not allowed | needs review |
| Receipt dated in the future, or older than 30 days | needs review |
| Over the limit for its category | needs review |
| Over the auto-approval limit | needs review |
| None of the above | approved |

Limits and allowed currencies are in `policy.json`. The values there are examples, not a real company's policy.

## Setup

You need Python 3.10 or newer and a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

```bash
git clone https://github.com/Hanzokazama/expense-claim-checker.git
cd expense-claim-checker
python -m venv .venv
source .venv/bin/activate        # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then put your key in .env
```

On Windows (Command Prompt):

```cmd
git clone https://github.com/Hanzokazama/expense-claim-checker.git
cd expense-claim-checker
python -m venv .venv
.venv\Scripts\activate.bat
pip install -r requirements.txt
copy .env.example .env
```

### Your Gemini key: two ways

- **In `.env`** (as above). The server uses it for every request.
- **On the web page.** If there is no key in `.env`, the page opens a short setup: how to get a free key from Google AI Studio, a box to paste it in, and a **Test key** button. The test asks Google for the model's details with that key, so it sends no receipt and uses no quota. A working key is kept in your browser, for this tab only unless you tick **Remember on this device**, and is sent with each request in an `X-Gemini-Key` header. The server uses it for that one request and doesn't store it.

You can change or remove the key at any time from the key button on the page (bottom of the sidebar).

Your key stays in `.env`. The log (`audit_log.jsonl`) can contain details from real receipts, so it is ignored by git too. Don't commit either file.

## Try it

### Web page

```bash
uvicorn claim_checker.api:app --reload
```

Open `http://localhost:8000` (not the HTML file directly; the page needs the server). It has four views:

- **Check a receipt.** Enter an employee ID, pick a receipt (or one of the samples) and press **Check claim**. You see the decision, every rule marked PASS, FAIL or SKIP, a table of the arithmetic (each line, the subtotal and the total, computed against printed), and the fields that were read. For text receipts it also shows the exact text sent to Gemini, with the hidden parts marked.
- **Review queue.** Claims held for review. A reviewer enters their name and an optional note, then approves or rejects. Keys: J/K to move, A to approve, R to reject. The review is added to the log as a new line next to the original claim; nothing in the log is changed or deleted.
- **History.** Every claim in the log, newest first, with the rules' result and the final result. Click a claim to see its timeline: when it was checked, what the rules said, and who reviewed it.
- **Policy & what-if.** Shows the limits in `policy.json`. Pick a claim from the log and change the limits: the page runs the rules with both sets of limits side by side and highlights the rules whose result changes. This does not call Gemini, does not write to the log and does not change `policy.json`.

### Command line

`--today` fixes the date so the sample results don't change as time passes.

```bash
# Clean meal receipt: approved. Also shows personal details being hidden.
python -m claim_checker.cli samples/receipt_meal_ok.txt --employee E102 --today 2026-12-07

# Same receipt again: rejected as a duplicate
python -m claim_checker.cli samples/receipt_meal_ok.txt --employee E205 --today 2026-12-07

# Hotel bill over the lodging limit: needs review
python -m claim_checker.cli samples/receipt_lodging_over_limit.txt --employee E102 --today 2026-12-07

# Total doesn't add up: needs review
python -m claim_checker.cli samples/receipt_math_error.txt --employee E102 --today 2026-12-07
```

Delete `audit_log.jsonl` to start fresh.

Web API:

```bash
uvicorn claim_checker.api:app --reload
curl -F "employee_id=E102" -F "file=@samples/receipt_meal_ok.txt" http://localhost:8000/claims
```

The response has `claim_id`, `status`, `reasons`, the extracted `receipt`, `personal_data_masked`, `checks` (each rule with pass, fail or skip), `number_checks` (the arithmetic) and `sent_text` (what Gemini was sent, for text receipts). Add an `X-Gemini-Key` header to use a key other than the one in `.env`.

Other endpoints:

| Endpoint | What it does |
|---|---|
| `GET /setup` | Whether `.env` has a Gemini key, so the page knows to ask for one |
| `POST /setup/check` | Tests a pasted key with Google |
| `GET /policy` | The current limits |
| `GET /claims` | All claims in the log, newest first |
| `GET /claims/{claim_id}` | One claim and its review, if any |
| `POST /simulate` | Runs the rules on a receipt with different limits. No Gemini call, nothing logged |
| `GET /reviews` | Claims waiting for review |
| `POST /reviews/{claim_id}` | Records a review (approved or rejected, reviewer, note) |
| `GET /samples`, `GET /samples/{name}` | The sample receipts used by the page |

Interactive docs are at `http://localhost:8000/docs`.

## Accuracy

`accuracy/` has 12 made-up receipts and the correct answer for each one (`labels.json`). They cover some awkward cases: a DD/MM/YYYY date, "Rs." and "₹" instead of INR, amounts with commas, a USD receipt, a receipt with no bill number, a one-line fuel slip, a wrong total and a receipt with personal details.

```bash
python -m accuracy.check_accuracy
```

It reads each receipt with Gemini, runs the policy rules, and counts how many receipts each field was right on. Text is compared ignoring case and extra spaces, money within 0.01, everything else exactly. Nothing is written to the audit log.

Result of my run on 2026-12-08 with `gemini-2.5-flash` (full output in `accuracy/results.md`):

| Field | Correct |
|---|---|
| vendor_name | 12/12 |
| receipt_number | 11/12 |
| date | 12/12 |
| currency | 12/12 |
| category | 12/12 |
| line_item_count | 12/12 |
| subtotal | 12/12 |
| tax | 12/12 |
| total | 12/12 |
| status | 12/12 |

The one miss: on the fuel slip ("TXN 448812") Gemini returned `448812`.

This is a small set of clean, typed text receipts that I wrote myself. It shows the pipeline works end to end. It does not show how well it does on real photos or scanned PDFs, which I haven't measured.

## Deploy

`render.yaml` describes a free [Render](https://render.com) web service. In Render choose **New**, then **Blueprint**, and pick this repo. It sets `DEMO_MODE=1`, a 5 MB upload limit and a health check at `/health`.

No Gemini key is set on the server on purpose: each visitor pastes their own key in the setup dialog, so a public link can't use up yours. With `DEMO_MODE=1` the page warns that claims are visible to other visitors. The log lives on the server's temporary disk, so it is wiped on every restart or deploy. Free Render services sleep when idle, so the first visit can take about a minute.

## Settings

Set these in `.env`:

| Name | What it does | Default |
|---|---|---|
| `GEMINI_API_KEY` | Your Gemini key. Optional if you paste one on the page | none |
| `GEMINI_MODEL` | Which Gemini model to use | `gemini-2.5-flash` |
| `POLICY_PATH` | Where the policy file is | `policy.json` |
| `AUDIT_LOG_PATH` | Where the log is written | `audit_log.jsonl` |
| `MAX_UPLOAD_MB` | Largest file the API accepts | `10` |
| `DEMO_MODE` | Set to `1` on a public deploy to show the shared-demo warning | off |

## Tests

```bash
pytest
```

There are 38 tests. They use a stand-in for the Gemini client, so they run without a key or internet. They cover each policy rule and its pass/fail/skip check, the hiding of personal details (including a check that they never reach the model and that a long text is masked quickly), the upload size and text-length limits, duplicates, the log, what happens when Gemini is busy, the review queue, claim history and detail, the what-if endpoint (including that it writes nothing to the log), the key setup (including that a key from the page is used and never written to the log), the accuracy scoring and the rest of the API.

The web page itself has no automated tests. I checked it by hand in a browser at desktop and phone widths.

The tests check the code. For how well Gemini reads receipts, see [Accuracy](#accuracy).

## Project layout

```
claim_checker/
  schema.py      receipt fields and categories
  redact.py      hides emails, phone numbers, card numbers
  extractor.py   calls Gemini
  validate.py    checks the numbers, line by line
  policy.py      the rules, the decision and the pass/fail/skip list
  audit.py       the log, duplicate lookup, history and reviews
  pipeline.py    runs the steps in order
  config.py      reads settings from .env
  cli.py, api.py command line and web API
  static/        the web page (index.html)
policy.json      limits you can edit
accuracy/        labelled receipts and the accuracy script
samples/         made-up example receipts
tests/
```

Everything in `samples/` is made up, including the email, phone number and card (a standard test card number).

## Limits

- Only text receipts have personal details hidden. PDFs and images are sent as they are.
- The hiding uses simple patterns. It doesn't catch names or addresses (the sample name "Ravi Kumar" stays visible).
- Duplicate detection matches vendor, receipt number and total exactly. The same expense with a different receipt gets through.
- The what-if view skips the duplicate rule and uses today's date, so an old claim can show as "too old" there even if it passed when it was checked.
- A key pasted on the page travels to the server with each request. On your own computer that stays local. Anywhere else, the server needs HTTPS, or the key can be read on the way.
- The log is a local file. A real system would use a database with access control.
- The API and the page have no login, so don't put them on the public internet as they are. The reviewer name is whatever is typed in; it isn't checked.

## Ideas for later

- Monthly limits per employee
- Accuracy on real receipt photos and scanned PDFs
- Login, so reviews are tied to a real person

## Built with

Python, Google Gemini (`google-genai`), Pydantic, FastAPI, pytest

## Licence

MIT. See `LICENSE`.
