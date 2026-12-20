# Local product engineering results

This records the implementation phase. Subsequent live Groq, fresh-migration and browser
verification is recorded in [FINAL_VERIFICATION.md](FINAL_VERIFICATION.md). The earlier
"not performed" entries below describe that earlier phase, not the latest verification.

This phase implements the priorities in [the audit/plan](ENGINEERING_PLAN.md).
All testing used public synthetic descriptions or disposable synthetic databases.
No production records, private transaction history, deployment, push or paid service
was used. Earlier uncommitted work was preserved. No new migration is needed for
this phase; the existing private-feedback migration is still required on startup.

## Decisions and measured backend changes

Baseline was recorded before optimization in
[before.json](../backend/benchmarks/results/before.json); current results are in
[after.json](../backend/benchmarks/results/after.json), including individual runs and
CSV profiles. Python 3.12.6, warm-up, median of three timed runs; a separate run
measures Python peak allocations with tracemalloc.

| Operation / synthetic fixture | Before | After | Improvement |
|---|---:|---:|---:|
| Parse/classify CSV: 5,000 rows, five repeated descriptions | 6,293.07 ms | 136.40 ms | 46.1x |
| Dashboard service: 20,000 transactions | 311.86 ms | 91.02 ms | 3.43x |
| Single context lookup: owner has 5,000 saved preferences | 18.49 ms | 1.90 ms | 9.71x |
| Dashboard Python peak allocation | 9,276,348 B | 71,919 B | 99.2% lower |
| Lookup Python peak allocation | 1,694,384 B | 19,802 B | 98.8% lower |
| CSV Python peak allocation | 2,822,669 B | 2,406,152 B | 14.8% lower |

These are service microbenchmarks on in-memory SQLite, **not** HTTP response times,
concurrent-load results or production guarantees. Repeated descriptions favor the
CSV cache; a mostly unique-description import will benefit less. Tracemalloc does
not include NumPy/native memory, database server memory or process RSS. Timing varies
with host load. No connection-pool scaling or production query-plan claims are made.

Hypotheses and implementation:

- Repeated parsing/inference dominated the CSV profile. Replace iterrows with tuples,
  cache dates and description/direction inference within one import, and move parsing
  off the async event loop. Cache expires with the import; no cross-user cache exists.
  The benchmark measures parsing/classification, not the subsequent insertion commit.
  Upload reading is bounded; duplicate normalized headers, nonfinite and out-of-range
  amounts are rejected/skipped safely. Rupee/Rs/INR/accounting amounts are supported.
- Raw monthly amounts need not be materialized. Portable SQL EXTRACT/GROUP BY/SUM
  now returns monthly direction buckets for both dashboard and chat trend tools.
  Existing totals/parity tests pass on SQLite; PostgreSQL SQL compiles in a test.
- A manual write needs one preference, not every saved preference. Use the existing
  unique owner/context index for a point lookup. CSV still fetches owner preferences
  once for the whole import. No speculative indexes, Redis, queues or microservices.

## Categorization architecture and ML evidence

The automatic model and its acceptance threshold are deliberately unchanged:

1. An explicit user category is authoritative.
2. Exact normalized direction/purchase-context memory is scoped to the signed-in user.
   Multipurpose merchants require specific context; no broad fuzzy merchant matching.
3. Indian narration/context rules and conservative general-purpose rules.
4. Direction handling and compact TF-IDF/Multinomial NB numeric-JSON inference;
   accept only at the existing .99 score gate. This is not calibrated 99% correctness.
5. Optional configured LLM fallback for single writes, with existing category validation;
   CSV imports make no categorization LLM calls. Unresolved rows remain NULL/Needs Review.
6. A separate small NB review ranker offers up to three advisory suggestions. User choice
   and Save are required. Explicit Other is a confirmed category, distinct from unresolved.

Private corrections and preference matching remain isolated by owner. Global-training
consent is off by default; this phase does not train on correction records. Forget and
consent controls remain intact. Suggestions are not counted as automatic coverage.

### New hypothesis: nearest neighbors rather than another classifier

Could similar public examples improve cold-start decisions with less classifier fitting?
[retrieval_study.py](../backend/ml/retrieval_study.py) tests cosine nearest neighbors
over the previously cached public MiniLM embeddings. It requires all k neighbor labels
to agree plus a minimum similarity. k in {1,3,5}, similarity in {.70,.80,.85,.90,.95}.
Selection maximizes tuning coverage at >=95% observed assigned accuracy; only the
selected candidate is evaluated on the validation confirmation partition.

Source: the previously audited DoDataThings v2 **US synthetic** dataset, declared MIT.
The script asserts source SHA-256
`0424aed6e76f74a5b3b1ff61ccec43bc321622e6806da353b910b3b2c8108f6e`.
The fitted neighbor index uses 9,823 training rows only. Validation has 4,463 rows,
partitioned into 2,242 tuning and 2,221 confirmation rows (merchant-proxy group seed97;
original group seeds42/43). No final/test labels select this candidate.

| Same 2,221 confirmation rows | Existing pipeline | Selected retrieval candidate |
|---|---:|---:|
| Overall accuracy, unresolved counts as a miss | 20.40% | 13.55% |
| Macro F1 | .226 | .264 |
| Automatic coverage | 20.49% | 13.96% |
| Accuracy among assigned categories | 99.56% | 97.10% |
| Incorrect automatic assignments | 2 | 9 |
| Unresolved/review rate | 79.51% | 86.04% |

Candidate k=5/minimum similarity=.70 had tuning coverage 20.96%, assigned accuracy 98.30%
and eight errors. It loses useful coverage on confirmation despite higher macro F1.
**Rejected:** do not ship an encoder and ~15.1 MB neighbor index for worse accuracy and
coverage. Runtime has no new inference dependency. Cached embeddings are public and
source-specific, not verified user examples; do not call their labels human-confirmed.
All candidates, selected per-category precision/recall/F1/support and resource figures:
[retrieval.json](../backend/ml/product/retrieval.json). Baseline confirmation metrics:
[threshold_review.json](../backend/ml/refinement/threshold_review.json).

This is reused validation and therefore exploratory, not an untouched final evaluation.
First-token grouping can miss aliases; inherited source preparation removes duplicates
and conflicting normalized labels before the recorded split. This is not proof of
perfect merchant isolation or an independent deployment-quality test. No new claims
are made from previously inspected final/test sets. No runtime cold-start accuracy
improvement was established in this phase.

### Evidence carried forward, not newly measured user performance

On all 4,463 deduplicated validation rows, automatic overall accuracy remains 17.32%,
macro F1 .253, coverage 17.41%, assigned accuracy 99.49%, four incorrect assignments,
review 82.59%. Groceries/Shopping/Dining still have zero correct automatic assignments;
Shopping has weak raw predictions and broad stores do not reveal basket contents.
More lenient thresholds were not reliably supported by prior confirmation results.

The separate repeat-containing 13,168-row synthetic stream had cold coverage 29.29%,
overall 28.55%, macro F1 .345, assigned accuracy 97.46%, 98 errors, review 70.71%.
Sequential perfect-label feedback raised coverage 62.97%, overall 62.52%, macro F1 .737,
assigned accuracy 99.28%, 60 errors, review 37.03%. These are **previously measured**
oracle-memory results; 4,936 corrections were required. They are not measured real-user
performance or free cold-start improvement. Full category reports and SVM/MiniLM/hybrid
comparisons: [engineering report](../backend/ml/engineering/README.md).

Prior review ranking improved all-uncertain top-3 recall 45.04% -> 52.71%, conditional
hit rate 56.89% -> 73.60%, on 3,686 unresolved validation rows. This phase changes review
interaction/explanations, not ranking weights or those metrics. Detailed category
diagnosis, prior dataset provenance/rights checks and suggestion results:
[cold-start report](../backend/ml/cold_start/README.md). That investigation did not
verify accessible, authentic Indian purpose-labelled data with audited compatible
labels and suitable rights. No new unverifiable dataset was added or paid search used.
The useful next data improvement is consented, independently labelled Indian narration
examples with merchant/purpose metadata and a new locked merchant-separated evaluation.

Warm automatic inference took median **0.923 ms**, p95 **3.411 ms**; review suggestions
took median **0.094 ms**, p95 **0.277 ms**, on 1,000 public descriptions. Model/source
hashes, p50/p95 and Python allocation measurements are in
[runtime_profile.json](../backend/ml/product/runtime_profile.json). These exclude DB,
memory lookup, network, cold model loading and encoder work. Retrieval timing in its
JSON measures batched cached-vector search/index construction, not an end-to-end
embedding request. Do not compare those timings as equal workloads.

## Useful review and frontend changes

- Select up to 100 pending rows, choose a category and explicitly confirm the batch.
  Backend validates owner/id and pending state; stale or missing rows reject the entire
  batch. Each confirmation records private feedback; incompatible categories for the
  same context within a batch are not memorized. Global training stays off by default.
- Dashboard links directly to the review queue; unresolved spending stays in totals.
- Alt+1..3 fills an available suggestion; Ctrl+Enter submits the editor. It never saves
  merely because a suggestion arrived. Full category picker remains available.
- Suggestions explain discriminative text terms when present, and say when text evidence
  is limited. A term must favor that category over every other model class. These are
  training-pattern associations, not verified purchase contents or confidence guarantees.
- Existing rows conflicting with a current matching-context preference get an advisory
  review button. Applying the preference fills the picker only; Save is still required.
  No historical transaction is automatically rewritten.
- Assistant lookup/verification badges and copy describe the actual checks rather than
  promising hallucination-free answers or that every CSV row gets a category.

No human correction-time study was performed. In the browser smoke fixture, three
rows were confirmed in one bulk POST, versus three single-edit writes. This is a request
count observation, not a measured time saving, user study or categorization score gain.

## Assistant reliability and limits

Baseline audit found silent date/month broadening, malformed JSON treated as empty
arguments, and tool errors marked grounded. There was no numeric support check,
identical-call cache or explicit application timeout. New behavior:

- Per-tool Pydantic schemas reject malformed dates, reversed ranges, invalid categories,
  non-integer/bool limits and unexpected keys before SQL. Authentication supplies owner;
  a model-supplied owner is rejected. Errors are structured and provider/database details
  are not returned. A missing month can default; an invalid supplied month cannot.
- Successful lookups alone set grounded. Error-only turns cannot return guessed financial
  figures. Identical name/canonical-argument calls share one result within the same turn.
- Financial calculations stay SQL/Decimal based. Transaction-list sums explicitly cover
  only returned rows; limit+1 detects truncation accurately.
- Numerical atoms in draft prose must occur in successful tool evidence (excluding merchant
  and description strings). Unsupported drafts become deterministic ledger summaries with
  no extra model call. Dates and Indian comma formatting are recognized.
- SDK timeout 12s/max_retries 1, completion deadline 35s, bounded rounds, at most eight requested
  calls per round, bounded history 8 turns/4,000 characters per turn. Prior chat and merchant
  text are explicitly untrusted. The deadline bounds provider waiting; not a DB/API SLA.

**Limits:** numeric occurrence is not semantic verification. A model can assign a real amount
to the wrong category, use a wrong comparison, or make an unsupported nonnumeric claim.
Valid unsupplied derived calculations can be rejected. The deterministic fallback can be
less directly responsive than the requested analysis. Prompt injection is mitigated, not
proven impossible. No live Groq evaluation, hallucination rate or provider latency was
measured; automated tests use scripted adversarial responses and real disposable SQL.
Remaining high-value work is a consent-safe task-specific live provider evaluation and
semantic answer checks, plus representative data and concurrency/PostgreSQL testing.

## Verification and reproduction

- Backend: **141 tests passed in 52.27s** after final fixes. Includes existing auth, CRUD,
  budget/dashboard, CSV, memory/consent and model tests, plus adversarial tool validation,
  invented numbers, malformed JSON, cache behavior, provider timeout sanitization, atomic
  review rollback, invalid-id isolation, conflicting preferences and discriminative hints.
- PostgreSQL: the actual monthly SQL query compiles with the PostgreSQL dialect while
  retaining owner filters. No live PostgreSQL server/migration/concurrency run was done.
  SQLite integration uses fresh in-memory schemas; this phase introduced no new migration.
- Frontend: TypeScript and production Vite build passed. Oxlint completed with zero errors
  and existing React/Fast Refresh warnings; no claim of a warning-free lint run.
- Browser: isolated SQLite/temp database, Groq disabled, synthetic account only. Verified
  login, dashboard/review total, review link/filter, three-row bulk confirm, empty queue,
  preference mismatch warning, explicit preference fill, suggestions/explanation display,
  Alt+1 selection, Ctrl+Enter creation, and zero captured browser console errors.
  No mobile-device, accessibility audit or live AI-browser testing was performed. The
  final explanation-term correction is covered by a regression test. Test servers stopped.
- No production load test, real bank benchmark, user study, paid inference or deployment.

Run from the repository root, PowerShell:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe benchmarks/product_benchmark.py --label check
.\.venv\Scripts\python.exe ml/runtime_profile.py "$env:TEMP/wallet-transactions-v2.csv"
.\.venv\Scripts\python.exe ml/retrieval_study.py "$env:TEMP/wallet-transactions-v2.csv"
```

The benchmark creates only an in-memory database. ML studies require the recorded public
CSV and, for retrieval, recorded MiniLM cache from prior experiments. Missing inputs fail
explicitly; no automatic download, credential or paid service is used. Experiment-only
dependencies are separate from runtime. Regenerating embeddings requires the previous
public-data engineering script; do not substitute private transaction descriptions.

```powershell
npm --prefix frontend run build
npm --prefix frontend run lint
```

Normal two-terminal startup from the project root is unchanged:
` .\backend\run-dev.cmd ` and ` npm --prefix frontend run dev `.
Do not run the normal launcher against production credentials. For isolated UI QA,
`backend/benchmarks/smoke_server.py` explicitly creates a new temporary SQLite DB,
clears Groq and binds127.0.0.1:8011; use Vite with API URL pointing to that sandbox.

## Main changed files in this phase

- Backend transaction service/router/schema: import caching, thread offload, bulk review,
  preference advisory fields and additive APIs.
- `services/monthly_aggregate.py`, dashboard, tool executor: shared portable aggregation.
- Categorization memory/explanations: indexed lookup and cautious suggestion evidence.
- `tools/validation.py`, `services/answer_verification.py`, chat service/router/schema:
  fail-closed arguments, successful-result grounding, numerical checks, cache/time bounds.
- Frontend transaction page/table/dialog/API/types, dashboard and chat page, auth/settings
  copy: review controls, keyboard, explanations, review callout, verification labels.
- `tests/test_product_reliability.py`, updated chat test; benchmarks/results/scripts;
  `ml/retrieval_study.py`, `ml/runtime_profile.py`, `ml/product/*`; README and this report.
  Other dirty files include preserved work from earlier phases, not all newly changed here.

## Interview explanation

“AskYourWallet uses a selective hybrid pipeline: explicit choices and private context
memory come first, then purpose-aware rules and a compact text classifier. Uncertainty
remains visible for user confirmation rather than being disguised as Other. I tested
heavier embedding retrieval on grouped validation, rejected it when coverage and errors
worsened, and improved the review process instead. The assistant uses authenticated,
read-only database tools with validated arguments and conservative numerical checks;
SQL and Decimal handle money. Profiling justified per-import memoization, indexed memory
lookups and SQL aggregation. I distinguish synthetic benchmark results from real-world
claims and preserve privacy and consent throughout.”
