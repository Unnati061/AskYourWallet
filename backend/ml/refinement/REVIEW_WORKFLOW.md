# Final threshold and review-workflow check

## Decision

Keep the existing context rules, one bank Naive Bayes classifier and **0.99** score
threshold. No new classifier or transformer was trained. More automatic coverage
was not supported at the 95% assigned-accuracy target. Stop model experimentation
until better labelled data is available.

Only the existing 4,463 validation rows were used. They were divided by first-token
group into 2,242 threshold-tuning rows and 2,221 confirmation rows (seed 97). Both
halves are part of previously reused validation data, so this is exploratory, not
a fresh independent test. No previous test/final file was opened for this check.

Temperature scaling fits one scalar on tuning rows by minimizing negative log
likelihood. It selected temperature 1.5 (tuning NLL 2.129 -> 2.056), but better NLL
did not translate into reliable additional assignments. Both raw and scaled
probabilities were evaluated with global and category-specific thresholds.
Category gates required at least 25 accepted tuning examples, >=95% observed
accuracy and a >=90% Wilson lower bound. Unsupported categories abstained.
Global thresholds were selected on tuning data to maximize coverage at >=95%
assigned accuracy. Confirmation data checked whether the improvement transferred.

| Candidate | Confirmation assigned accuracy | Coverage | Wrong assignments |
|---|---:|---:|---:|
| Existing raw 0.99 | 99.56% | 20.49% | 2 |
| Tuning-selected raw global 0.60 | 79.63% | 46.20% | 209 |
| Raw category-specific | 80.17% | 32.46% | 143 |
| Temperature-scaled global 0.50 | 80.31% | 41.15% | 180 |
| Temperature-scaled category-specific | 80.00% | 27.69% | 123 |

Exact counts, configurations, calibration grid, category thresholds and metrics are
in `threshold_review.json`. No successful tuning-set result was promoted despite
failing confirmation. Reused validation and merchant-proxy splitting remain limitations.

## Why the three categories have little/no automatic coverage

| True category | Validation rows | Raw top-one correct | Correct scores >=0.99 | Highest correct score |
|---|---:|---:|---:|---:|
| Groceries | 457 | 179 | 0 | 0.9361 |
| Shopping | 177 | 22 | 0 | 0.8702 |
| Transport | 204 | 79 | 3 | 0.9968 |

The 0.99 gate explains zero Grocery/Shopping model acceptance, but lowering it is
not sufficient: Shopping's raw prediction is usually wrong, and weaker thresholds
failed confirmation. Twenty Grocery, twenty Shopping and eight Transport rows had
no known features; most misses are not simply out-of-vocabulary. Broad retailer
rules cannot reliably infer basket contents. Transport had three correct validation
assignments despite zero assignments in the earlier final sample: its coverage is
unstable across merchant groups, not disabled in code.

## Implemented review flow

**Explicit category -> conservative context rules -> existing income handling ->
bank model (0.99) -> optional manual-entry LLM -> Needs Review if unresolved.**
CSV still makes zero LLM calls. A missing/error/Other LLM result means unresolved;
it is not treated as evidence for Other. Live LLM accuracy was not evaluated.

- An unresolved transaction stores `category = NULL`, using the already-nullable
  database column. No schema migration or new spending category is needed.
- Explicit `category = "Other"` remains a confirmed user choice. It survives edits
  when explicitly submitted, and is not mixed with the review queue.
- Transactions has a **Review uncertain transactions** button and **Needs review**
  category-filter option. Clicking a row's Needs review label opens the existing
  edit form. Selecting a category (including Other) and saving removes it from the queue.
- `GET /api/transactions?needs_review=true` provides owner-scoped filtering and
  pagination; `false` filters confirmed rows. Existing requests still work.
- Import responses add `needs_review_count` and a review-count message.
- Dashboard and assistant category summaries label unresolved spending Needs Review.
  All spending remains in totals; unresolved rows do not count as Other-budget spend.
- Existing persisted Other rows are unchanged: their original provenance is unknown,
  so they cannot safely be relabelled automatically. Existing NULL rows show as pending.
- Corrections are saved only to that transaction. They do not silently retrain models
  or become cross-user merchant rules.

## Complete-pipeline measurement (validation replay, no live LLM)

The actual CSV and manual resolver were replayed over all 4,463 validation rows and
gave identical categories. Automatic decisions are unchanged from the 0.99 baseline:

| Measurement | Before | After |
|---|---:|---:|
| Assigned accuracy | 99.49% | 99.49% |
| Coverage | 17.41% (777/4,463) | 17.41% (777/4,463) |
| Incorrect automatic assignments | 4 | 4 |
| Overall accuracy (unresolved counts as missed) | 17.32% | 17.32% |
| Macro F1 | 0.253 | 0.253 |
| Unresolved rate | 82.59%, labelled Other | 82.59%, Needs Review |
| Confirmed Other assignments | Not distinguished | 0 in this automatic-only replay |

The zero confirmed-Other count reflects this replay, not a reduction in uncertainty.
No user corrections are included in these accuracy figures. The earlier final-sample
97.29% assigned accuracy / 22.74% coverage remains historical; it was not reused
for threshold selection or advertised as a newly improved result.

### Validation per-category performance

| Category | Precision | Recall | F1 |
|---|---:|---:|---:|
| Dining | — | 0.000 | 0.000 |
| Education | 1.000 | 0.008 | 0.016 |
| Entertainment | 1.000 | 0.005 | 0.010 |
| Groceries | — | 0.000 | 0.000 |
| Healthcare | 0.986 | 0.460 | 0.628 |
| Housing | 0.990 | 0.852 | 0.916 |
| Insurance | 1.000 | 0.128 | 0.226 |
| Personal Care | — | 0.000 | 0.000 |
| Shopping | — | 0.000 | 0.000 |
| Subscriptions | 1.000 | 0.008 | 0.015 |
| Transfer | 0.997 | 0.903 | 0.948 |
| Transport | 1.000 | 0.015 | 0.029 |
| Travel | 1.000 | 0.103 | 0.186 |
| Utilities | 1.000 | 0.396 | 0.568 |

Dash means no assignments, not measured perfect precision. Category support counts
are included in the JSON report. These synthetic validation results do not establish
real Indian-statement performance.

## Verification

**98 backend tests passed in 32.24s.** Added regression coverage checks NULL vs explicit
Other, review filtering/pagination, owner isolation, correction persistence, import
review counts, no import LLM calls, dashboard separation and Other-budget correctness.
API tests use in-memory SQLite and do not change user data.

Frontend TypeScript check and production build passed using a temporary output folder.
Frontend lint completed without errors, with existing React/Fast Refresh warnings.
No deployment, push, database migration or production-data changes were performed.

Reproduce the validation-only analysis from project root:

```powershell
backend\.venv\Scripts\python.exe backend/ml/threshold_review.py PATH_TO_V2_CSV
```

The practical gain is honest handling of uncertainty and an existing-interface
correction path, not a claimed increase in model accuracy or automatic coverage.
