# FinAudit AI

**Live demo:** https://finaudit-ai-keti.onrender.com (free plan: the first visit can take about a minute to wake up)

Checks a DCF model or an AI-written equity note against the company's annual report, and shows the page, the calculation and a confidence level for every problem it finds.

![Audit screen](docs/audit-screen.png)

## What it catches

On the bundled sample (a **fictional** company with 15 planted mistakes) it finds all 15 and raises nothing on the clean versions of the same files.

| In the annual report | In a valuation workbook | In written analysis |
|---|---|---|
| Totals that don't add up (checked against the other year's column, so honest layouts aren't flagged) | Inputs that differ from the report: revenue, shares, debt, cash | Figures that differ from the report |
| Profit and balance sheet lines that don't tie | Typed numbers in calculated rows | Growth rates, margins, ratios recalculated under every common definition |
| The same line printed with two values | Formulas that break their row's pattern | Wrong unit (lakh vs crore) and wrong year |
| | Saved values that no longer match their formulas | Statements the report contradicts or does not support |
| | Terminal value, discount factors, EV-to-equity bridge, per-share value | Opinions and forecasts listed as "not checked", not judged |

Every finding links to the exact number on the report page, highlighted, and an analyst can confirm or reject it. Those review decisions are saved and exported.

## How it works

```
annual report PDF ──► read pages, keep every word's position ──► statement tables ──► figures with page + box
model .xlsx       ──► formulas and saved values               ──► recalculate in Decimal
note .md/.docx    ──► sentences and the numbers in them       ──► recalculate from the report's figures
                                                                         │
                                         findings: source page, calculation, confidence ◄┘
```

* **The AI never supplies a number.** All arithmetic is `decimal.Decimal`; the Excel formula engine is cross-checked against LibreOffice in the tests.
* **AI is off by default.** With `FINENGINE_AI=ollama` a local model (Ollama) gives a second opinion on statements without numbers, and its answer is thrown away unless it quotes the report word for word. Paid APIs (`FINENGINE_AI=openai`) are supported but never on by default.
* The shared engine (`engine/finengine`) is reused by the other projects in this portfolio.

## Tested on real annual reports

The FY2024-25 integrated annual reports of **Infosys** (369 pages) and **TCS** (336 pages) are read correctly:
32 hand-checked consolidated figures (total assets, liabilities, equity, revenue, and the cash roll-forward for both years)
all match, and neither report raises a false alarm. Getting there meant handling what real PDFs do:

* **Consolidated, not standalone.** Figures come from the primary statements of the chosen basis; summary tables that show standalone and consolidated side by side are skipped, and the two bases are never mixed.
* **Broken fonts.** Parts of the TCS report store digits as other characters (every 4 reads `ϰ`). FinAudit finds the ten-character run, checks the mapping against the years in the document, converts it, and says so in the audit notes. If the evidence is not conclusive, it changes nothing.
* **Spaced-out text.** `1, 59, 629` becomes `1,59,629`; labels with dropped letters (`Net han ge in as h ...`) are matched only when one known line item clearly fits.
* **Each line on its own statement.** "Trade payables" on the cash flow statement is a change, not the balance, so it is not compared with the balance sheet.

The PDFs are not stored in the repository; see `tests/real/README.md` to run these tests.

## Run it

```bash
docker compose up          # http://localhost:8000, then "Try the sample files"
```

or locally:

```bash
python -m venv .venv && . .venv/bin/activate
pip install ./engine ".[dev]"
(cd web && npm ci && npm run build)
finaudit serve             # http://localhost:8000
finaudit check samples/meghna_annual_report_with_error.pdf samples/meghna_dcf_with_errors.xlsx samples/meghna_ai_note_with_errors.md
```

## Public demo

`FINAUDIT_DEMO=1` turns on demo mode: each visitor sees only their own audits, uploads are limited (10 audits an hour, 40 MB a file) and everything is deleted after 24 hours.

To host it free on Render: New > Blueprint > this repo. `render.yaml` sets everything. Render then asks for three values:

| Setting | Example |
|---|---|
| `AI_API_URL` | `https://api.groq.com/openai/v1` |
| `AI_MODEL` | `openai/gpt-oss-120b` |
| `AI_API_KEY` | your key, typed only into Render's dashboard |

The key stays on the server and is never sent to visitors (`tests/test_demo.py` checks this). Leave it empty to run without AI.

Render's free plan sleeps after 15 minutes without visitors, so the first page load can take about a minute.

## Tests

```bash
pytest -q        # 220 tests
```

* `test_finaudit.py`: every mistake in `samples/answer_key.json` is found, nothing else is flagged, clean files raise no alarms.
* `test_robustness.py`: 80 randomly generated statements in different layouts (crore, lakh, million; FY2025, 2024-25, 31 March 2025; Indian and Western digit grouping; with and without a note column), half with a planted error; scanned and password-protected PDFs; claim wording variants.
* `test_engine.py`: number parsing, Decimal maths, the formula engine, the AI quotation guard.

## Limits

* Reads text PDFs. Scanned reports need OCR first, and the app says so.
* Table reading is tuned for Indian annual reports with year columns. Unusual layouts can be missed; the "Figures read" tab shows exactly what was read.
* It does not judge whether assumptions (growth, margins, WACC) are reasonable, apart from terminal growth.
* **The sample files are synthetic.** Meghna Polymers Ltd does not exist and every figure is invented.

MIT licence.
