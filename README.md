# AskYourWallet

**[Open the live app](https://frontend-delta-cyan-rok78wslbe.vercel.app)**

For a demo, click **Fill in the seeded demo account**, then **Sign in**. The first sign-in
may take about a minute while the backend starts. Sign-in now retries temporary startup
failures for up to 90 seconds and displays its connection status. Network failures no
longer erase a saved login. See [availability findings and verification](docs/RELIABILITY.md).

Deployment recovery (20 December 2026) uses a replacement **free Render PostgreSQL**
database. Its scheduled expiry is **19 January 2027**; export/migrate demo data before
then to keep it available. Render's free API service can also sleep after inactivity.
The additive presentation loader supports an explicit `--hosted` option for authorized
Render demo provisioning; it never replaces existing ledger data.
Recovery includes live PostgreSQL migration/seeding, public browser sign-in and
deployed dashboard/budget verification: [deployment recovery report](docs/DEPLOYMENT_RECOVERY.md).

A personal finance assistant you can talk to. It imports your bank statements, categorises the
transactions, tracks per-category budgets, and answers questions about your money in plain
English, with scoped ledger lookups and checks for unsupported numerical claims.

The backend requires successful lookups for data questions and replaces answers containing
unsupported numerals with a deterministic ledger summary. This checks numerical support,
not semantic correctness or financial advice. Inspect the per-answer lookup trail.

Latest local engineering work, reproducible benchmarks, rejected ML experiment, validation
and remaining limits: [Engineering results](docs/ENGINEERING_RESULTS.md).

Final verification (27 November 2026): **141 backend tests pass**, frontend build passes,
and all four read-only assistant tools worked in live Groq chats against a disposable
synthetic ledger. Live PostgreSQL testing remains unverified because no usable local
server is installed/running. See the [verification report](docs/FINAL_VERIFICATION.md)
and [controlled demo checklist](docs/DEMO_CHECKLIST.md), including a synthetic CSV fixture.

Excel import verification (20 December 2026): **162 backend tests pass**. Direct `.xlsx`,
legacy `.xls` and CSV uploads now support a read-only preview and explicit confirmation.
Password-protected `.xlsx` opening and the complete browser import flow were checked
using fictitious SBI-style statements in a disposable local account. No real SBI customer
statement was inspected. See [statement import](docs/STATEMENT_IMPORT.md) for supported
formats, safeguards and limits.

## Screens

| Screen | What it does |
|---|---|
| **Dashboard** | Month summary, spending by category, 6-month income/expense trend, recent activity |
| **Transactions** | Filterable table, create/edit/delete, Excel/CSV statement upload, password entry, preview and skipped-row report |
| **Budgets** | Per-category monthly limits as jar fills, over-budget flagging, recurring or single-month scope |
| **Chat** | Natural-language Q&A over your data, with the tool trail behind each answer |
| **Settings** | Account, theme, assistant availability, the canonical category list |

Transactions preserve explicit user categories, then use keyword rules, a selective offline
trained classifier, and finally the optional LLM. Uncertain offline predictions abstain.
Statement import uses rules, private contextual memory and the local classifier without per-row network calls; unresolved
expenses are marked **Needs review**. Explicitly chosen `Other` remains a confirmed category.
Money in/out records cash direction, independently of its category. Receipts need earnings
evidence (such as salary, payroll or interest credit) to become `Income`; unmatched receipts
remain unclassified. A person name, UPI/CR, UPI/DR or bank TFR marker alone does not establish
income or a personal transfer. Users can confirm the purpose in the editor and save a private
context preference. Incoming receipts bypass the expense model and LLM fallback.
See [model training and evaluation](backend/ml/README.md) for measured coverage and limitations.

The latest **local-only** engineering update adds private contextual merchant memory,
user-confirmed correction history with training consent off by default, Indian-purpose
narration rules, and a Forget preferences control. Corrections can help matching future
transactions without turning a broad store into a blanket category rule. No private data
trains the global model. See [model comparisons and personalization results](backend/ml/engineering/README.md)
for actual SVM/embedding/hybrid experiments, synthetic replay limitations and migration details.
The normal backend launcher applies the new additive migration automatically on local startup.

The focused cold-start study did not support another automatic-model change. It adds optional
top-3 category suggestions to the editor, using a small public-data-only ranking profile.
Suggestions require a user choice and Save; they never count as automatic coverage. On the
same uncertain synthetic validation rows, top-3 recall improved **45.04% -> 52.71%**, with
**73.60%** hit rate when suggestions are shown. These are exploratory results, not real Indian
performance or a measured reduction in review time. See the [cold-start study](backend/ml/cold_start/README.md)
for dataset provenance, rejected automatic candidates, per-category results and reproduction.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19 · TypeScript · Vite · Tailwind CSS · shadcn/ui · Recharts |
| Backend | Python 3.12 · FastAPI · SQLAlchemy 2 (async) · Alembic |
| Database | SQLite out of the box; PostgreSQL (Supabase / Neon free tier) by changing one env var |
| Auth | JWT — `python-jose` + `passlib`, tokens issued by the API itself |
| AI | Groq free tier (`openai/gpt-oss-120b`) with tool-use / function calling |
| Transaction model | TF-IDF + Naive Bayes for bank descriptions; offline JSON/NumPy inference |
| Statement import | pandas, openpyxl, xlrd, msoffcrypto-tool; bounded preview and explicit confirmation |

Everything runs on free tiers. No paid API is required, and the app is fully usable with no AI key
at all — only the chat page needs one.

## Local development (Windows and VS Code)

Open this folder in VS Code. You need Python 3.12 and Node.js 22 or newer installed once.
The project uses SQLite locally, so PostgreSQL is not required. Backend settings and the
frontend API URL are already configured for local development in the example env files.

### One-time setup for a fresh checkout

Open a VS Code PowerShell terminal at the project root and run:

```powershell
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
```

For a fresh `backend\.env`, replace the example `JWT_SECRET_KEY` with a generated development
secret. This command prints one; paste its output into `backend\.env`:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`DATABASE_URL` in the example already selects SQLite. `GROQ_API_KEY` is optional; without one,
signup, transactions, Excel/CSV import, budgets and the dashboard work normally, while live AI chat is
disabled with an explanation. Install frontend packages once:

```powershell
npm --prefix frontend install
```

### Start the app

Open **two VS Code terminals** at the project root and run exactly one command in each.

**Terminal 1 — backend:**

```powershell
.\backend\run-dev.cmd
```

This applies pending migrations, seeds the demo account only when creating a brand-new local
database, then starts the API. Existing SQLite data is preserved across restarts.

**Terminal 2 — frontend:**

```powershell
npm --prefix frontend run dev
```

Open <http://localhost:5173>. API documentation is at <http://localhost:8000/docs>. Demo sign-in
(created automatically only for a new database): `demo@askyourwallet.app` / `demo12345`.

To use PostgreSQL instead, set `DATABASE_URL` in `backend\.env` to a PostgreSQL async driver URL.
The frontend's `VITE_API_URL` defaults to `http://localhost:8000/api`.

## Configuration

Runtime configuration and credentials are supplied through environment variables/.env. See
[`backend/.env.example`](backend/.env.example) for the annotated list — it covers the database URL,
JWT signing secret and lifetime, the Groq key and models, the tool-loop safety valve, and the CORS
origin. The frontend's single variable lives in [`frontend/.env.example`](frontend/.env.example).

## Tests

The normal suite uses disposable SQLite with a mocked AI provider. The separate
verification harness starts a real local API on a fresh migrated database; live Groq
requests are opt-in and use only fictitious fixture transactions. Reproduction commands,
what was actually tested and PostgreSQL limitations are in
[FINAL_VERIFICATION.md](docs/FINAL_VERIFICATION.md).

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-test.txt
.\backend\.venv\Scripts\python.exe -m pytest -c backend\pytest.ini
```

Tests cover auth and token handling, transaction CRUD and Excel/CSV import, the rules engine and its
LLM fallback, budget/dashboard aggregation, and the chat tool-use loop (against a mocked provider, so
the suite needs no API key and makes no network calls). Additional model tests cover abstention,
precedence, offline import, and real predictions through create/edit/import API endpoints.

Frontend checks:

```powershell
npm --prefix frontend run lint
npm --prefix frontend run build
```

## How the assistant stays grounded

`POST /api/chat` sends the question, a capped slice of history, and four read-only tool definitions
to Groq. If the model asks for a tool, the **backend** runs the corresponding query against the
signed-in user's rows and feeds the result back; the model only ever sees data the API chose to
return. The loop repeats until it produces prose, bounded by `GROQ_MAX_TOOL_ROUNDS`.

The tools are `get_transactions`, `get_spending_by_category`, `get_budget_status` and
`get_monthly_trend`. Safeguards include:

- `user_id` is bound from the authenticated request, never from model output, so a hallucinated id
  cannot reach another account's data.
- If a question looks like it is about actual figures and the model tried to answer without calling
  anything, the request is retried once with tool use forced.
- Strict argument schemas reject invalid dates, categories and unexpected fields before SQL.
  Tool errors do not qualify as successful grounding. Identical calls are cached within a turn.
- Numeric tokens in a draft must occur in successful results; otherwise a deterministic summary
  replaces the draft without another model call. This does not prove correct category attribution,
  comparisons or statements expressed without numerals. It can reject valid unsupplied calculations.
- Provider completions have a 12-second timeout, bounded rounds and a 35-second completion deadline.
  Provider failures produce a sanitized retryable error; this is not an end-to-end response SLA.

The response carries tool records, `verification` and a `grounded` flag. Grounded means at least
one successful lookup, not that every claim is correct. Transaction-list totals cover returned
rows only; monthly aggregate tools provide whole-month totals. See the
[engineering report](docs/ENGINEERING_RESULTS.md) for tests and limitations.

## Trained transaction categorisation model

The current local pipeline uses **conservative context rules + one TF-IDF / Multinomial
Naive Bayes bank-description classifier**. The household model has been retired from automatic
decisions. Specific purpose (e.g. Costco Pharmacy) takes precedence over broad merchant names;
street-address keywords and ambiguous department-store guesses are suppressed.

The final validation-only calibration check did not support lowering the 0.99 threshold:
temperature scaling and category-specific thresholds increased errors on confirmation groups.
Automatic accuracy/coverage are unchanged. Unresolved rows now display **Needs review**, with
a filter and review button in Transactions. Choose a category (including Other) in the existing
editor to resolve them. NULL represents pending review; explicit Other is distinct. Spending
totals still include pending rows, while dashboards and budgets keep them separate from Other.
No migration or automatic relabelling of existing Other rows is performed.
See [threshold evaluation and review workflow](backend/ml/refinement/REVIEW_WORKFLOW.md) for
measured results, per-category performance and limitations.

Validation selected the simpler policy with a **0.99** model acceptance threshold. On a separately
reserved 1,944-row synthetic final evaluation, assigned-category accuracy increased **60.59% ->
97.29%**, while coverage fell **45.16% -> 22.74%**, Other rose **54.84% -> 77.26%**, overall accuracy
fell **27.37% -> 22.12%**, and macro F1 fell **0.359 -> 0.261**. This precision-first trade-off
reduces wrong automatic labels rather than forcing coverage. These are synthetic US results,
not real Indian statement performance. Coverage remains insufficient for broad automatic use.

See the [current refinement report](backend/ml/refinement/README.md) for validation candidates,
final-set isolation, per-category results, reproduction and interview explanation. The
[earlier audit](backend/ml/AUDIT.md) documents the superseded two-model pipeline. Nothing was
deployed. Runtime uses numeric JSON/NumPy with no new training dependencies or API key required
for local classification. Existing rows are not automatically reclassified.

### Original household dataset and training

Training uses the [Daily Transactions Dataset by prasad22 on Kaggle](https://www.kaggle.com/datasets/prasad22/daily-transactions-dataset).
After duplicate removal and filtering to expenses with at least 15 examples per source category,
2,127 of the original 2,461 records remain across 16 labels. Missing notes become empty text.
The stratified split uses 1,275 training, 426 validation, and 426 held-out test records with
`random_state=42`. The text encoder and classifier are fitted only on the training records;
the validation set selects the acceptance threshold without using test labels.

The shipped artifact contains vocabulary, IDF values, coefficients, and intercepts as numeric JSON.
The API uses NumPy for inference, so running the app requires neither pickle loading nor additional
scikit-learn/SciPy dependencies. Training dependencies are separate from runtime dependencies.

### Integration and fallback behaviour

The current classification order is **explicit user category → private context memory → Indian-purpose rules → conservative context rules → bank model → optional
LLM fallback**. Only expenses reach the model. CSV import uses rules and local inference without
per-row LLM requests; unresolved expenses have a null category and display as Needs review.
Refund/reversal descriptions without a verified purpose remain pending. Feedback is private;
remembering a preference and consenting to future training are separate controls. The existing
income-handling step remains in place before expense ML inference.

For historical reproduction only, household model predictions were accepted when confidence was at least **0.50** and their source
label maps unambiguously to an app category. Supported mappings include Transportation → Transport,
Health → Healthcare, Apparel → Shopping, and Beauty → Personal Care. Broad labels such as Food
and Household abstain because they span multiple app categories. Blank text, unseen vocabulary,
and uncertain predictions also abstain. Existing records are not automatically reclassified.

The bank model uses a validation-selected **0.99** threshold. Blank/OOV descriptions abstain.
Manual LLM fallback has an eight-second timeout and a bounded one-hour success cache.

### Historical household model evaluation results

| Held-out test measurement | Result |
|---|---:|
| Accuracy before confidence/category filtering | 67.37% |
| Macro F1 before filtering | 0.538 |
| Predictions accepted by the model | 59 of 426 (13.85% coverage) |
| Correct accepted predictions | 58 of 59 (98.31% accepted accuracy) |

**98.31% applies only to accepted predictions, not all transactions.** Coverage is measured before
the app's keyword rules; the model's additional coverage after rules may be lower. These results
come from one household's records with a random split, which can share merchant patterns across
splits. Performance on independent bank statements has not yet been measured, and model confidence
is not a calibrated guarantee of correctness.

The originally supplied model achieved a reproduced 93.19% accuracy using additional fields,
including human-entered subcategory text. With subcategory and payment mode unavailable, its
accuracy fell to 51.64%. The app therefore uses the retrained text-only classifier with abstention.

Examples when no category is selected: `Costco Pharmacy` → Healthcare; `Costco Gas` → Transport;
`mobile recharge` → Utilities. Broad names and uncertain descriptions can abstain.
Set `ML_CATEGORIZATION_ENABLED=false` in `backend/.env` to disable the local classifier. Missing
or unreadable artifacts fall back to the existing categorisation path without blocking writes.

See the [model documentation](backend/ml/README.md) for all category mappings and retraining
commands, the [training script](backend/ml/train.py), and the [evaluation results](backend/ml/evaluation.json)
for the dataset checksum, threshold selection, and per-category metrics.

## Project structure

```
backend/
  app/
    routers/        # One module per domain: auth, transactions, budgets, dashboard, chat, categories
    models/         # SQLAlchemy ORM models + the canonical category list
    schemas/        # Pydantic request/response contracts
    services/       # Business logic, incl. categorization/{rules,ml,llm}.py
    tools/          # Groq tool definitions and the executor that runs them against the DB
  alembic/          # Migrations
  ml/               # Trained JSON artifact, training script, evaluation results and documentation
  tests/
  seed.py           # Demo dataset
frontend/
  src/
    features/       # Feature-first: auth, transactions, budgets, dashboard, chat, settings
    components/     # Shared UI (Money, PageHeader, states) + components/ui primitives
    hooks/          # useApiQuery, useCategories, useDebouncedValue
    lib/            # API client, formatters, types, category→icon map
    app/            # Routing, shell, theme
```

Routes are code-split, so the Recharts-heavy dashboard is not in the initial bundle.

## Deployment

The repository is ready for a Vercel frontend and Render API deployment. The included
[`render.yaml`](render.yaml) creates the FastAPI service, a managed PostgreSQL database, runs
migrations before each deployment, and generates the production JWT signing secret. It converts
Render's standard PostgreSQL connection string to the async driver URL the application requires.

1. In Render, choose **New +** → **Blueprint**, select this GitHub repository and its `main`
   branch, then apply the detected `render.yaml`. Copy the API's public URL after deployment.
   Enter `GROQ_API_KEY` only if you want live AI chat; all other features work without it.
2. In Vercel, import this GitHub repository and set its root directory to `frontend`. Add
   `VITE_API_URL` with the value `https://YOUR-RENDER-API.onrender.com/api`, then deploy. The
   checked-in `frontend/vercel.json` preserves React routes
   on direct links.
3. In Render's environment settings, add `FRONTEND_URL` with the exact Vercel deployment origin,
   such as `https://askyourwallet.vercel.app`, then redeploy the API. This enables browser CORS
   access only from the deployed UI.

Do not commit `.env` files or paste the Groq key into repository settings. The production database
is intentionally separate from the local SQLite database.

## Not in scope

Receipt OCR, live bank connections, multi-currency, investment tracking and automatic
recurring-transaction detection are all deliberately out of the MVP.

## License

MIT
