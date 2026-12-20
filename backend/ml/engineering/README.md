# Categorization engineering update — 26 November 2026

## Implemented architecture

**Explicit user choice -> private contextual preference -> Indian-purpose rules ->
conservative general rules -> existing direction handling -> compact offline model
-> optional manual-entry LLM -> Needs Review.**

Refund/reversal narrations with no explicit user category or remembered purpose
abstain instead of being called salary or guessing the original purchase. This
app still has no dedicated refund accounting type; amount/direction handling is
unchanged. CSV follows the same offline rules/model policy, then applies private
memory in one owner-scoped database lookup per import. It never calls an LLM.

The main new engineering capability is a **private verified-feedback loop**, not
another increasingly complicated global classifier. Narrow Indian-purpose rules
handle UPI-wrapped Swiggy Instamart vs Swiggy/Zomato, pharmacy, utility bills,
explicit self-transfers, petrol and education fees. A UPI/NEFT/IMPS reference, bank
name, Paytm handle, or unknown beneficiary alone does not identify spending purpose.
Seven handwritten Indian-narration regression cases are tests, not a real-data benchmark.

## Actual model experiments

Public dataset: [DoDataThings US transaction categories v2](https://huggingface.co/datasets/DoDataThings/us-bank-transaction-categories-v2), declared MIT.
No newly verified real Indian purpose-labelled dataset was available from the prior
source investigation. We did not substitute synthetic Indian data and call it real.
Retained 18,383 deduplicated normalized descriptions. The existing deterministic
first-token group split was reused: 9,823 training, 4,463 validation and 4,097
previously inspected exploratory test rows. New classifiers use 7,962 fitting and
1,861 group-separated calibration records within training (seed 81). TF-IDF vocabulary
is fit only on fitting rows. Class-wise sigmoid calibration is fit on calibration
rows only. No test labels select thresholds or runtime. First-token grouping is a
merchant proxy, not a guarantee that aliases are separated.

Experiments actually run:

- Existing word TF-IDF / Naive Bayes baseline.
- Word TF-IDF / Linear SVM, and word+character TF-IDF / Linear SVM, C=1.
- Naive Bayes / SVM agreement hybrid.
- MiniLM sentence embeddings + Logistic Regression, C=5, with sigmoid calibration.
- SVM / MiniLM agreement hybrid: accept only agreeing top-one labels, with mean
  probabilities; otherwise abstain. No fitted test-set ensemble weights.

Embedding encoder: [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2),
Apache-2.0, 384 dimensions, executed locally through the Qdrant ONNX distribution
using FastEmbed. Public-data embeddings were cached in TEMP. No paid inference,
private descriptions or correction records were used for these experiments.

All model comparisons use the same conservative rule stage to isolate classifier
effects. Thresholds .50/.60/.70/.80/.90/.95/.98/.99 were selected on validation to
maximize coverage at >=95% observed assigned accuracy. Exact candidates and class
reports are in `comparison.json`; experiment versions/source hash in `provenance.json`.

| Candidate | Validation coverage | Validation assigned accuracy | Exploratory test coverage | Exploratory test assigned accuracy | Test errors |
|---|---:|---:|---:|---:|---:|
| Existing NB | 17.41% | 99.49% | 24.04% | 95.03% | 49 |
| Word SVM | 7.78% | 99.14% | 16.38% | 97.17% | 19 |
| Word+character SVM | 7.66% | 99.12% | 15.26% | 97.28% | 17 |
| NB/SVM agreement | 7.66% | 99.12% | 15.26% | 97.28% | 17 |
| MiniLM + Logistic Regression | 16.96% | 96.04% | 31.66% | 95.84% | 54 |
| SVM/MiniLM agreement | 18.55% | 97.10% | 33.61% | 98.47% | 21 |

**Runtime decision:** keep the compact model and add private memory. The embedding
hybrid wins validation coverage but only by **1.14 percentage points**: 51 additional
assignments yield 31 additional correct labels and 20 additional mistakes. It needs
an encoder, an SVM, model downloads/cache and additional runtime dependencies.
That validation trade-off does not justify making it the default. Its stronger
exploratory test result was not used to overturn the validation-based decision.
Experiment scripts and metrics are kept; unused candidate weights are not shipped.
The app still needs no FastEmbed/ONNX/scikit-learn dependency to run categorization.

The baseline used all original training rows; new candidates reserved calibration
rows and therefore had fewer fitting examples. This comparison measures the tested
practical recipes, not an exhaustive or equal-training-budget ranking of algorithms.
Confidence estimates and validation-selected thresholds are not correctness guarantees.

## Private memory and feedback

When an authenticated user explicitly selects a canonical category on creation or
corrects one on edit, the application records a private feedback event. Merely
applying an automatic prediction or editing notes does **not** create confirmed
training examples. Consent is off by default. Two new tables are owner-scoped:

- `merchant_preferences`: SHA-256 of normalized **direction + description context**,
  category and source transaction. Matching removes bank wrappers, numeric IDs and
  UPI handle domains, but retains merchant/purpose words and their order. This is
  exact normalized-context matching, not unrestricted fuzzy merchant matching.
- `category_feedback`: previous/confirmed category, normalized description snapshot,
  direction, whether memory was saved, timestamp, source transaction and explicit
  future-training permission. Snapshots are still sensitive/private, not guaranteed
  anonymous. They do not include amount, balance or full account/reference numbers.

Amazon/Flipkart/Costco/Target/Walmart/Reliance/Paytm/mall/marketplace without an explicit
purchase-purpose word are **not memorized**. For example Amazon Groceries does not
match Amazon Electronics. Direction changes do not reuse an expense preference.
Unknown contexts, extremely long or unusable keys and ambiguous single-token names
can be skipped. Known multipurpose detection is not exhaustive; even an identical
narration can hide different purchases. The user can opt out of remembering each
correction or forget all preferences. Latest explicit correction wins for the same
context, and corrections never recategorize existing historical rows automatically.

The edit dialog exposes separate Remember and future-training consent checkboxes.
Transactions offers **Forget my category preferences**, with confirmation, removing
that user's memory and correction history/permissions but preserving transactions.
Deleting a source transaction or changing its context removes sourced preferences;
deletion also removes associated feedback. Existing migrations/DB schemas remain
compatible through the additive migration described below.

Private history endpoint (latest 100): `GET /api/transactions/category-feedback`.
Consent revoke/update: `PUT /api/transactions/category-feedback/{id}/consent`.
Forget memory/history: `DELETE /api/transactions/category-memory`.
All queries include authenticated owner IDs; another user receives no history and
cannot edit consent. Both SQLite and PostgreSQL use atomic owner/key upserts.

**No global feedback trainer or cross-user export exists.** Consent only records
future permission; no private feedback is currently used for global training,
even when permission is true. Any future training process must separately filter
valid consent, remove PII and perform a reviewed export. Existing optional Groq
inference still sends merchant information as before when configured; this feature
does not upload correction history, and evaluation mocks that fallback.

## Full-pipeline personalization experiment

`personalization_replay.json` evaluates 13,168 public synthetic rows belonging to
the 213 previously held-out merchant-prefix groups. Repeated transactions are
deliberately retained **within** this stream; this is a personalization evaluation,
not the deduplicated classifier benchmark above. No group crosses the training split
under the proxy. Input order is the dataset's row order, not real chronology.

Each row is predicted first. Only afterwards, if it was wrong or unresolved, an
oracle reveals its source label and updates private context memory. That correction
never makes the current row an automatic success. Future matching contexts can reuse
it. The same actual resolver/key code is used; persistence/isolation is tested via
API/database regression tests separately. There is no future-label lookahead.

| Metric, same 13,168-row stream | Previous pipeline | New rules, empty memory | With sequential verified feedback |
|---|---:|---:|---:|
| Overall accuracy | 26.60% | 28.55% | 62.52% |
| Assigned accuracy | 97.28% | 97.46% | 99.28% |
| Coverage | 27.35% | 29.29% | 62.97% |
| Macro F1 | 0.315 | 0.345 | 0.737 |
| Incorrect automatic assignments | 98 | 98 | 60 |
| Needs Review | 72.65% | 70.71% | 37.03% |

Memory hit 4,484 rows, storing 3,106 context keys; 4,936 human/oracle corrections
were still required. This is **not** 62.97% zero-effort cold-start coverage. Perfect
oracle labels and repetitive generated templates can overstate benefits compared
with real users. Source labels themselves may be ambiguous. It is exploratory,
previously inspected synthetic data, not a new independent final test or measured
real Indian banking performance. Per-category precision/recall/F1 is in the JSON.

## Verification and local startup

Main changed files for this engineering update:

- `app/services/categorization/memory.py`, `indian.py`, `app/services/transaction.py`:
  private memory, contextual rules, correction capture and CSV integration.
- `app/models/categorization_feedback.py`, `app/models/__init__.py`,
  `alembic/versions/d4e5f6a7b890_private_categorization_feedback.py`: additive tables.
- `app/schemas/transaction.py`, `app/routers/transactions.py`: memory/consent controls,
  private correction history, revoke and forget APIs.
- `frontend/src/features/transactions/TransactionDialog.tsx`, `TransactionsPage.tsx`,
  `api.ts`, `frontend/src/lib/types.ts`: separate controls and forget confirmation.
- `ml/engineering_compare.py`, `personalization_replay.py`, `engineering/*.json`,
  `requirements-experiments.txt`: reproducible public-data experiments and metrics.
- `tests/test_personal_memory.py`: personalization, privacy and Indian narration tests.
- Root/model README files: current flow, evidence and local migration instructions.

- **114 tests passed in 37.54 seconds** after formatting and final fixes. Includes memory reuse,
  multipurpose isolation, user isolation, consent ownership/revocation, CSV memory,
  forget/delete/opt-out, direction changes, note-edit feedback exclusion and Indian
  narration fixtures, alongside existing auth/budget/dashboard/API tests.
- Frontend TypeScript + production build passed; output was generated in TEMP.
- New Alembic revision `d4e5f6a7b890` was upgraded, downgraded and upgraded again
  on a disposable SQLite database. PostgreSQL SQL generation is checked offline;
  no live PostgreSQL/production database was contacted.

Continue using the normal two commands: `backend/run-dev.cmd` and
`npm --prefix frontend run dev`. The backend launcher applies additive migrations
before starting. If starting Uvicorn directly, run Alembic upgrade head first on
your intended **local** database. The existing user database was not migrated during
this task; no production data, deployment config or GitHub state was changed.

For optional public-data experiments only, install `requirements-experiments.txt`
in a separate environment along with backend requirements, then run:

```powershell
python backend/ml/engineering_compare.py --csv PATH_TO_PUBLIC_V2_CSV --embeddings
python backend/ml/personalization_replay.py PATH_TO_PUBLIC_V2_CSV
```

The encoder downloads public weights on first use. Runtime categorization does not
download models. Raw datasets/caches and unused candidate weights stay outside the
repository. Existing final/test files are already consumed; new real-world claims
require an independently labelled Indian dataset with appropriate permissions,
merchant/account/time separation and a fresh reserved final set.
