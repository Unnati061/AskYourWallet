# Final end-to-end verification — 27 November 2026

**Ready for a controlled local demo on SQLite, with the limitations below.** This is
not a production sign-off. No model redesign, application feature, deployment, push
or production write was performed. No confirmed application bug requiring a runtime
change was found in these checks. Changes are verification utilities, fixture data
and documentation only; previous implementation work remains intact.

## Environment and isolation

The configured application database is SQLite. Verification deliberately ignored its
DATABASE_URL and JWT secret: a new temporary SQLite database and generated JWT key
were passed to a separate Uvicorn process. Two synthetic accounts, fictitious
transactions and budgets exercised the actual HTTP API and committed migrations.
No existing ledger, account, private transaction history or production endpoint was
read. Groq received only the verification account's fictitious transaction results.
Credentials and access tokens are not included in the reports.

PostgreSQL availability was checked through PATH tools, Windows services/processes,
local ports5432/5433 and the known installation directory. No server was running;
`C:/Program Files/PostgreSQL/17` contains a data directory but no server/client
binaries. That existing data directory was not opened or modified. Docker was not
available. No PostgreSQL installation, existing-cluster start or external DB access
was attempted. Consequently **live PostgreSQL migrations and application execution
remain untested**. SQL compilation/generation is useful but not a substitute.

## Results

| Check | Actual result |
|---|---|
| Complete backend suite | **141 passed in 54.10s**; disposable SQLite, mocked provider |
| Frontend TypeScript + production build | Passed; 2,574 modules transformed |
| Frontend lint | Completed with zero errors; existing React/Fast Refresh warnings remain |
| Fresh SQLite migrations | Base -> previous revision -> head; repeated upgrade is safe |
| Existing-row preservation | Latest upgrade preserved a pre-existing synthetic transaction amount/category |
| Latest migration reversal | Head -> previous -> head completed on a disposable database |
| Current Alembic head | `d4e5f6a7b890` |
| PostgreSQL compatibility checks | Full base-to-head migration SQL generated successfully; actual monthly query compiles in regression suite |
| Real HTTP signup/login | Passed, including wrong-password rejection and unauthenticated401 |
| CSV + categories | Eight rows imported; purpose rules correctly split Costco Pharmacy/Costco Gas; four unresolved |
| Needs Review vs Other | Pending rows stay NULL; explicit Other is separately filterable |
| Top-3 suggestions | Groceries first for `grocery supermarket`; up to 3 advisory choices; no feedback or review-state write |
| Atomic bulk correction | Three explicit corrections committed; foreign-id batch404; stale batch409 and rollback confirmed |
| Context memory | Changed UPI reference reused the same owner's confirmed purpose; another account did not inherit it |
| Ownership | Foreign transaction read/edit/delete, bulk confirmation, budget edit and consent modification rejected |
| Consent | Default false; explicit opt-in and revocation both worked; feedback owner-scoped |
| Forgetting | Removed only owner's preferences/feedback, kept ledger rows and other account's feedback; next ambiguous import required review |
| Dashboard/budgets | Exact reconciliation against known values, including grouped category and monthly totals |
| Live financial chat | **4/4 real turns passed**: correct expected tool and required fixture numerals |
| Browser | Login, dashboard/budget figures, CSV upload, pending filter, two-row confirmation, advisory explanations, keyboard selection/save, unconfigured-chat state and sign-out passed; zero captured console errors |

Raw synthetic-only evidence:
[real HTTP/live AI report](verification/final_http.json),
[migration preservation report](verification/migration_preservation.json).
The initial HTTP run checked empty-schema migration transitions; the separate
preservation run added an old-schema row before applying the latest migration.

The browser reused the disposable HTTP fixture database after the scripted run.
It first showed expense₹725.50, income₹5,000.00, net₹4,274.50, pending₹25.00 and
Groceries₹255/₹300 with₹45 remaining. Subsequent UI upload/review/keyboard operations
intentionally changed only this disposable fixture; those later totals are not the
earlier scripted reconciliation point. The browser's Groq key was deliberately
cleared to verify graceful disabled behavior. Live Groq was verified separately
through the running real HTTP server, not claimed as a browser test.

## Exact financial reconciliation

After the initial eight-row CSV, three confirmations, explicit Other and one
memory-matched₹25 import, the API returned:

- Expense₹700.50; income₹5,000.00; net savings₹4,299.50.
- Groceries₹255.00, Transport₹200.00, Healthcare₹125.50, Dining₹100.00, Other₹20.00.
- Groceries budget₹300.00; used₹255.00; remaining₹45.00; usage85%.
- Category sum and November monthly trend both matched expense₹700.50.
- A second account's₹9,999 purchase was absent from the first account's totals.

After forgetting and another₹25 ambiguous import, the ledger retained all earlier
rows while that new row required review. This explains the later browser totals.

## Live Groq function calling

Configured model: `openai/gpt-oss-120b`. Four actual local `/api/chat` turns, with
real provider completions and database queries, produced HTTP200 and
`grounded=true`, `verification=numbers_supported`:

| Requested task | Observed tool | Local HTTP duration | Checked figures |
|---|---|---:|---|
| November spending/categories | get_spending_by_category | 1.911s | ₹700.50 total; breakdown reconciled |
| Groceries budget | get_budget_status | 1.122s | ₹255 spent; ₹300 limit; ₹45 left;85% |
| Two-month trend | get_monthly_trend | 1.230s | October zeros; November₹5,000 income/₹700.50 expense/₹4,299.50 net |
| Healthcare transactions | get_transactions | 1.381s | Costco Pharmacy₹125.50; filtered dates/category |

These are four observed chat-turn durations including local HTTP/provider/tool work,
not four provider requests: a tool-use turn makes multiple provider completions.
They are not a latency SLA, statistically meaningful hallucination rate or exhaustive
tool-selection benchmark. Synthetic answers were inspected in addition to the harness
checking expected tool names and required numeric tokens. No private data was sent.
Existing mock tests cover malformed arguments, provider errors, unsupported numbers,
error-only grounding and caching; live outage/rate-limit retries were not induced.

## Actual implemented architecture

- React/TypeScript/Vite frontend -> authenticated FastAPI API -> SQLAlchemy async
  database layer. SQLite is the verified local default; PostgreSQL/asyncpg remains
  supported in configuration but live compatibility is not established by this run.
- Categorization: explicit selection -> private normalized purchase-context memory ->
  purpose-aware Indian/general rules -> direction/compact TF-IDF NB -> optional single-
  transaction LLM fallback -> Needs Review. Refund ambiguity remains reviewable.
  CSV classification is offline, batched for insertion and cached within each import.
- Review: separate small NB top-3 ranker, discriminative text explanations, explicit
  save, bounded atomic bulk confirmation and advisory preference-conflict warnings.
  Suggestions do not improve measured automatic coverage merely by being displayed.
- Corrections/memory are owner-scoped. Global-training consent is off by default;
  recording consent does not imply any global training job has run. Forget removes
  preferences/feedback while preserving confirmed transaction categories.
- Assistant: four read-only tools; owner bound from authentication, strict argument
  validation, SQL/Decimal calculations, bounded history/calls/timeouts, per-turn cache,
  numeric support checks and deterministic fallback summaries.

No financial formulas or model weights were changed in this verification phase.

## Performance evidence and limitations

Previously measured warm synthetic service medians remain: CSV5,000 repeated rows
6,293 ->136ms; dashboard20,000 rows312 ->91ms; single preference lookup among5,000
18.49 ->1.90ms. These were **not rerun** in this verification phase; see the
[engineering report and raw profiles](ENGINEERING_RESULTS.md). They are not API or
production latency guarantees. Real chat timings above are newly measured.

Automatic cold-start performance is still restrictive. On the prior deduplicated
synthetic validation set: overall accuracy17.32%, macro F1 .253, coverage17.41%,
assigned accuracy99.49%, four wrong automatic labels, review82.59%. The separate
repeat-containing synthetic stream had29.29% cold coverage. These denominators differ.
No new ML performance evaluation or real Indian accuracy claim is made here. See
[model evidence and dataset limitations](../backend/ml/cold_start/README.md).

Numeric occurrence checks do not prove correct meaning, category attribution,
comparisons, date interpretation or nonnumeric claims. Suggestions can be wrong;
private memory can reproduce a mistaken user confirmation. CSV skips invalid rows
and does not implement duplicate-import prevention; import the demo fixture only
once per fresh account. Currency parsing supports INR/Rs/₹; statement signs still
follow the documented negative-out/positive-in convention or explicit debit/credit.

Not performed: live PostgreSQL, production deployment/data checks, concurrency/load
testing, real bank-data validation, formal security/accessibility audit, mobile-device
testing, exhaustive live provider/injection/outage testing or a human review-time study.
The app is suitable for a supervised local demonstration, not autonomous financial
decisions or a claim of production readiness.

## Reproduce safely

From the repository root:

```powershell
Push-Location backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe benchmarks/final_verification.py --migration-only
.\.venv\Scripts\python.exe benchmarks/final_verification.py --live-groq
Pop-Location
npm --prefix frontend run build
npm --prefix frontend run lint
```

Omit `--live-groq` for offline HTTP verification. The live option uses the configured
key and sends only the utility's fictitious rows, never the configured ledger.
No key means the live portion is skipped, not reported as passed. It creates a new
temporary DB/JWT, applies migrations and stops its server automatically. Raw results
are rewritten on each run. The fixture is dated November2026; the relative two-month
trend assertion reflects this run's date and must be reconsidered for later months.
Do not alter the production database URL or point this utility at an existing database.

Normal app startup remains exactly the two commands in the
[README](../README.md#start-the-app). Use the
[demo checklist](DEMO_CHECKLIST.md) with a fresh synthetic account; the disposable
verification accounts are not installed in the normal application database.
