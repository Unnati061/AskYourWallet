# Categorization audit (26 November 2026)

Historical audit of the initial two-model implementation. The current pipeline is documented
in [refinement/README.md](refinement/README.md); its precision-first policy retires household
inference from application decisions. Results below are retained as historical evidence.

## What was actually measured

Coverage means a non-Other assignment, not a correct assignment. Accuracy counts
abstentions as errors on this benchmark; accepted accuracy excludes abstentions.
Macro F1 averages over ground-truth classes. No production data was read or changed.
No live LLM requests or production deployment were performed.

The original 67.37% accuracy / 0.538 macro F1 concerns 16 household source labels,
not the 17 app categories. Its 13.85% coverage and 98.31% accepted accuracy concern
only the model's 59 accepted test predictions, before rules. A replay of the old
offline pipeline on the same 426 rows yields 21.13% coverage and **78.87% Other**.
Only 142 labels map unambiguously to app categories: on that subset the old pipeline
has 48.59% accuracy, 0.508 macro F1, 51.41% coverage and 94.52% accepted accuracy.
Full app-category accuracy on these 426 rows is not identifiable without relabelling.

With the additional model, this original test split reaches 27.46% coverage and
72.54% Other. On the 142 mapped rows, accuracy stays 48.59%, macro F1 is 0.507,
coverage rises to 59.15%, and accepted accuracy falls to 82.14%. Thus additional
assignments do not demonstrate improved correctness on the household subset.
This is a material limitation rather than evidence that less Other is always better.

## Why coverage was low

- Only 8 of 16 source labels map to usable app labels. Food alone accounts for
  182/426 test rows; it combines groceries and dining. Household is similarly broad.
- One household's short notes contain missing context, local shorthand and skewed
  class frequencies. Text alone cannot recover the missing distinction.
- A 0.50 uncalibrated score gate rejects many otherwise mappable predictions.
  Lowering it blindly would increase errors, rather than fix the missing labels.
- The original row split can put recurring descriptions/merchant patterns in both
  train and test. It provides weak evidence of generalization to unfamiliar merchants.
- Existing rules have their own assumptions: Target -> Groceries, Netflix ->
  Entertainment. Other datasets legitimately label these Shopping/Subscriptions.
- CSV never called the LLM. Missing keys, provider errors and unresolved manual
  entries also resolve to Other. Model-only coverage did not measure these paths.

## Alternative data and experiments

Source: https://huggingface.co/datasets/DoDataThings/us-bank-transaction-categories-v2
(MIT, synthetic US statement descriptions). Its card and limitations were inspected.
68,000 input rows become 18,383 unique normalized descriptions after excluding
Fees (no app equivalent), Income (direction handled separately), blank descriptions,
and 15 normalized texts with contradictory labels. Restaurants -> Dining,
Transportation -> Transport, Subscription -> Subscriptions and Rent/Mortgage -> Housing.
No Gifts & Donations examples are available. Data is downloaded separately, not bundled.

Processor prefixes, numeric reference tokens and punctuation are removed consistently
in training and inference. Identical normalized descriptions are deduplicated before
splitting. First normalized token groups are disjoint: 9,823 train, 4,463 validation,
4,097 test rows, using GroupShuffleSplit seeds 42 and 43. This is a conservative
merchant-prefix proxy, not a verified merchant/entity split: aliases may still leak,
and generic first words can group unrelated merchants. Numeric variants cannot
cross splits under the same normalized prefix. Test labels do not choose models or
thresholds; fitted models are not refitted after testing. This test set has now been
inspected and should not be used for future tuning.

Four candidates: sublinear word TF-IDF (1–2 grams) + Logistic Regression, character
TF-IDF (3–5 within-word grams) + Logistic Regression, combined features + Logistic
Regression, and word TF-IDF + Multinomial Naive Bayes. Thresholds .20–.90 are chosen
on validation only, maximizing coverage subject to >=90% observed accepted accuracy.
Word LR and combined LR failed that precision target at all tested thresholds.
Character LR achieved 8.07% validation coverage at .90; Naive Bayes achieved 19.22%
at .90, with 92.07% accepted accuracy. Naive Bayes was selected. A transformer was
not trained: no validated real-world advantage justifies its deployment cost here.

Selected Naive Bayes on held-out grouped test: raw accuracy **54.70%**, macro F1
**0.513**, selective coverage **29.90%**, selective accuracy **92.00%**. Its raw
score is lower than the old 67.37%, but those numbers use different datasets,
taxonomies and splits and cannot be treated as a regression comparison.

## Same-test old versus new pipeline

On all 4,097 held-out synthetic expense descriptions, with LLM disabled:

| Metric | Old rules + legacy ML | New rules + legacy ML + bank ML |
|---|---:|---:|
| Overall accuracy | 22.77% | 37.25% |
| Macro F1 | 0.333 | 0.466 |
| Non-Other coverage | 38.69% | 53.40% |
| Other rate | 61.31% | 46.60% |
| Accuracy among non-Other assignments | 58.86% | 69.74% |

The actual CSV parser and manual resolution path were both replayed over the test
set and gave identical predictions with a mocked unavailable LLM. CSV processed
4,097 rows in 8.46 seconds (~484 rows/sec) on this machine, including parsing and
classification, not database writes. This is a single local measurement, not an
API latency SLA. Manual resolution reached the LLM fallback for 1,909 rows.
Provider accuracy, latency and cost remain unmeasured; mocks are not AI validation.

New-model-first was also investigated; its pipeline accuracy was 40.76%, but it
changed existing category decisions and reduced accuracy on the original mapped
household subset. The implemented order preserves previously accepted predictions;
this deliberately sacrifices some synthetic benchmark accuracy. The test result
of this ordering is diagnostic, not a fresh independent confirmation.

## Implementation and interview explanation

Manual category -> keyword rules -> existing household model -> bank-description
model -> optional LLM -> Other. Income handling remains unchanged. The bank model
fills gaps left by the existing model. TF-IDF gives important words larger weights;
Naive Bayes combines learned word/category evidence to choose a category. When its
score is below .90 or no known words exist, it abstains. Scores are not calibrated
probabilities or guarantees, and domain shift can make confident errors.

Inference uses numeric JSON and NumPy; no pickle execution, transformer download,
new runtime dependency, API change or schema migration. CSV makes zero LLM calls.
Manual LLM responses have an eight-second deadline with SDK retries disabled and
a bounded 512-entry, one-hour in-memory cache of successful categories. Errors and
Other are not cached so outages can recover. Cache keys are normalized merchant
strings; results are never persisted or used as training labels. Concurrent first
requests are not coalesced and separate workers have independent caches.

**This improves measured coverage, but does not meet a high-reliability goal for
most unfamiliar transactions.** Existing rule errors, legacy domain shift, missing
Indian merchants and synthetic data limit performance. The next useful input is an
independently labelled set of Indian statement descriptions with the app's exact
categories, anonymized merchant identifiers and ambiguous cases marked for review.
It should be split by merchant and date, with a reserved external test set. Without
that evidence, claiming 90%+ real-world end-to-end accuracy would be misleading.

## Evidence and reproduction

- `evaluation.json`: historical household model metrics (unchanged).
- `original_pipeline_audit.json` / `original_current_audit.json`: household replays.
- `experiments/experiment.json`: hashes, class supports, all candidates and thresholds.
- `runtime_evaluation.json`: actual CSV/manual pipeline metrics and timing.
- `experiment.py`: candidate training and JSON export; asserts sklearn/runtime parity
  below 1e-10 on held-out descriptions (observed 2.67e-15).
- `verify_pipeline.py`: actual path evaluation, no database writes or network calls.

Using the backend venv with training dependencies installed:

```powershell
backend\.venv\Scripts\python.exe backend/ml/experiment.py --csv PATH_TO_SYNTHETIC_CSV --output backend/ml/experiments
backend\.venv\Scripts\python.exe backend/ml/verify_pipeline.py PATH_TO_SYNTHETIC_CSV backend/ml/runtime_evaluation.json
backend\.venv\Scripts\python.exe backend/ml/audit_original.py --csv PATH_TO_HOUSEHOLD_CSV --output backend/ml/original_pipeline_audit.json
backend\.venv\Scripts\python.exe backend/ml/audit_original.py --csv PATH_TO_HOUSEHOLD_CSV --current --output backend/ml/original_current_audit.json
```

Training writes the bank artifact locally; it does not deploy. Set
`ML_CATEGORIZATION_ENABLED=false` to disable both local classifiers. Keep explicit
category selection available for corrections. No existing rows are reclassified.

Verification: `backend/.venv/Scripts/python.exe -m pytest -q` from `backend`:
**77 passed in 31.21s**. Includes create/edit/import endpoint regression tests,
blank/OOV rejection, missing-artifact fallback, disable flag, threshold handling,
LLM success-cache reuse and provider-error recovery. API tests use fresh in-memory
SQLite databases. The frontend and deployment configuration were not changed.
