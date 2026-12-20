# Cold-start preparation and review suggestions — 26 November 2026

## Conclusion

**No reliable automatic cold-start coverage improvement was established.** Keep the
automatic model/threshold and personalized memory unchanged. Implement the supported
ranking improvement as optional, user-confirmed top-3 suggestions in the transaction
editor. Suggestions never count as automatic assignments, never clear Needs Review
on their own, and do not save memory/feedback until the user chooses and saves.

The earlier 29.29% cold-start stream coverage is from a different, repeat-containing
stream. This phase uses the same 4,463 deduplicated validation rows for all candidate
comparisons. Do not compare percentages across those two denominators. No previously
inspected test/final metrics were used to select this change. Validation has already
been reused, so all results here are exploratory, not fresh independent evidence.

## Dataset research before training

| Source | Declared rights / provenance | Suitability decision |
|---|---|---|
| [Sumeetgpt Indian narrations](https://huggingface.co/datasets/Sumeetgpt/indian-transaction-categorization-synthetic) | MIT; publisher explicitly says all 970 rows are synthetic, generated from merchant lists and narration templates | Plausible Indian formats, but no real transactions. Its 21-label taxonomy merges Entertainment/Subscriptions and adds Loans, Investments, ATM/Cash and Fees; not a drop-in replacement or real-world test. |
| [Coder_Anand Indian banking text](https://www.kaggle.com/datasets/coderanand/indian-banking-transaction-text-dataset) | Apache-2.0; explicitly 11,000 synthetic narrations | Repetitive templates with randomized reference/amount fields. Food combines groceries/dining; Travel combines cabs, petrol, trains and hotels. EMI/Investment lack direct app equivalents. Unique raw strings do not imply independent merchants/templates. Not used for training. |
| [mitulshah worldwide transactions](https://huggingface.co/datasets/mitulshah/transaction-categorization) | Search preview advertises MIT; direct raw-card retrieval required authenticated authorized access | Could not inspect the underlying rows/provenance/label audit sufficiently. Did not bypass access restrictions, download restricted data or train on it. Preview examples are clean descriptions, not proof of authentic Indian bank narration quality. |

This search did **not** verify an accessible real Indian purpose-labelled dataset
with both appropriate rights and app-compatible audited labels. That does not prove
none exists. No new unverified dataset was added. Training below uses only the
already audited public [DoDataThings v2 synthetic dataset](https://huggingface.co/datasets/DoDataThings/us-bank-transaction-categories-v2), declared MIT.
No private financial history or correction records were accessed or trained on.

## New hypothesis and controlled comparison

Previous SVM/embedding experiments were not repeated. This phase tests a different
hypothesis: address and reference noise can hide purchase terms, and deleting every
digit-bearing token loses useful merchants such as 7ELEVEN. The candidate cleaner:

- Removes numbered street addresses and reference/processor noise.
- Removes long order codes and standalone numeric IDs, retaining short alphanumeric
  merchant tokens. Pure numeric brand names can still be lost: this is not a perfect
  merchant parser.
- Deduplicates training text after cleaning and removes conflicting normalized labels.
- Fits a fresh word unigram/bigram TF-IDF + Multinomial NB on the improved preparation.
- Also tests Complement NB as a new hypothesis for imbalanced class feature weighting.

The existing first-token merchant-proxy splits (seeds 42/43) are frozen. No feature
vocabulary or classifier is fit on validation. Candidate cleaning retains 6,309 unique
training rows from the original 9,823; no normalization-induced training/validation
text overlap was found. If overlaps exist on reproduction, their candidate model
features are suppressed. This is recipe evaluation with different post-cleaning
training sizes, not an equal-row-count causal estimate. Proxy grouping can still
miss merchant aliases. Labels used to construct the original cleaned source and
partitions are inherited from previous work; no test labels select this phase's policy.

| At the frozen 0.99 automatic score gate | Existing model | Cleaner NB | Cleaner Complement NB |
|---|---:|---:|---:|
| Raw top-one model accuracy | 42.48% | 52.54% | 52.54% |
| Complete-pipeline overall accuracy | 17.32% | 9.93% | 7.60% |
| Macro F1 | 0.253 | 0.193 | 0.155 |
| Coverage | 17.41% | 9.99% | 7.66% |
| Assigned accuracy | 99.49% | 99.33% | 99.12% |
| Incorrect automatic assignments | 4 | 3 | 3 |

The raw ranking improvement does not establish more reliable automatic assignments.
Score scales changed; 0.99 is not a calibrated guarantee. Therefore additional
threshold checks were necessary before rejecting automatic adoption.

## Threshold/additional-feature assessment

Split validation into 2,242 tuning and 2,221 confirmation rows by disjoint first-token
groups (seed 97). This is a confirmation within reused validation, not an untouched
final set. Global thresholds .50/.60/.70/.80/.90/.95/.98/.99 were chosen **on tuning
only**, maximizing coverage at >=95% assigned accuracy. Category-specific thresholds
required >=25 accepted tuning examples and >=95% observed accuracy; unsupported
classes abstained. Exact curves and category gates are in `validation.json`.

| Candidate selected on tuning | Confirmation coverage | Confirmation assigned accuracy | Errors |
|---|---:|---:|---:|
| Cleaner NB global 0.70 | 40.30% | 86.03% | 125 |
| Cleaner NB category-specific | 31.70% | 86.65% | 94 |
| Cleaner Complement NB global 0.50 | 22.06% | 91.84% | 40 |
| Cleaner Complement NB category-specific | 10.90% | 99.17% | 2 |

The last option meets precision but has less coverage than the existing baseline
(20.49% on that same confirmation partition). None supports the required gain.
Stop threshold experimentation instead of promoting tuning-set scores.

Direction is already used by the application. Reliable MCC, purchase contents and
linked refund/original-transaction information are unavailable in these training
records. Adding amount or merchant metadata without compatible labels would not
justify an accuracy claim. Refunds remain explicitly reviewable rather than guessed.

## Important category diagnosis

| True category | Validation rows | Existing raw top-one correct | No known features | Correct automatic assignments |
|---|---:|---:|---:|---:|
| Groceries | 457 | 179 | 20 | 0 |
| Shopping | 177 | 22 | 20 | 0 |
| Transport | 204 | 79 | 8 | 3 |
| Dining | 407 | 171 | 17 | 0 |
| Education | 244 | 10 | 10 | 2 |
| Healthcare | 302 | 151 | 7 | 139 |

Low coverage is not just OOV text. Shopping in particular lacks correct first-choice
evidence; broad retailers do not expose basket contents. The strict acceptance gate
filters plausible but unreliable choices, while source-label conflicts and unfamiliar
merchants limit generalization. Cleaner text increased OOV rates when misleading
address features were removed, while improving ranking for some categories. It did
not uniformly improve every category.

## Supported implementation: top-3 review hints

Keep the compact automatic model at 0.99. Add a **review-only** cleaner NB numeric
artifact (~660 KB) using the existing JSON/NumPy inference engine. This is a second
small ranking profile, not an automatic classifier ensemble or transformer runtime.
It uses only public synthetic training data. Runtime has no new dependency.

`POST /api/transactions/category-suggestions` requires authentication and accepts
description/direction. It does not fetch financial history, call an LLM, persist
anything or inspect private preferences. It returns at most three canonical category
names with `requires_confirmation: true`. Blank/OOV, refund/reversal, unavailable
model and disabled-ML cases produce no expense suggestions. Weak lists whose top-3
score mass is below .50 are suppressed. These uncalibrated scores are not displayed
as confidence percentages. Explicit income direction can suggest Income; that path
is not included in the expense benchmark.

The editor debounces requests, suppresses stale results, and displays buttons labelled
**Suggestions — verify before saving** only while no category is selected. Clicking
a button fills the existing category picker. It does not submit or clear the review
status until Save. The full category list remains available. Saving follows the same
private memory/consent controls as any user selection. A wrong human selection can
still create a wrong preference, so suggestions must not be presented as verified facts.

### Top-3 results on the same 3,686 unresolved validation rows

Correct category appearing anywhere in the shown list is a hit. All unshown/OOV rows
count as misses for top-3 recall. Conditional hit rate considers shown lists only.
Both models use the .50 score-mass display gate in this comparison.

| Measurement | Existing model used hypothetically for hints | Implemented review ranker |
|---|---:|---:|
| Lists shown | 2,918 (79.16%) | 2,640 (71.62%) |
| Correct category in a shown list | 1,660 | 1,943 |
| Top-3 recall over **all** uncertain rows | 45.04% | 52.71% |
| Conditional hit rate when a list is shown | 56.89% | 73.60% |

This supplies 283 more correct lists while showing 278 fewer lists. The previous app
did not expose suggestions; its column is a model-ranking comparator, not a measured
old user experience. With no display gate, the existing model reaches 50.81% recall
but only 52.66% conditional hit rate. Gate options 0/.50/.70 are recorded, not hidden.
No study measured seconds, clicks saved, user acceptance or completion accuracy;
reduced review effort remains a hypothesis rather than a claimed measurement.

### Per-category top-3 recall over unresolved rows (implemented display policy)

| Category | Uncertain rows | Hit count | Top-3 recall |
|---|---:|---:|---:|
| Dining | 407 | 266 | 65.36% |
| Education | 242 | 14 | 5.79% |
| Entertainment | 391 | 114 | 29.16% |
| Groceries | 457 | 277 | 60.61% |
| Healthcare | 163 | 60 | 36.81% |
| Housing | 18 | 17 | 94.44% |
| Insurance | 205 | 106 | 51.71% |
| Personal Care | 475 | 251 | 52.84% |
| Shopping | 175 | 38 | 21.71% |
| Subscriptions | 523 | 455 | 87.00% |
| Transfer | 38 | 32 | 84.21% |
| Transport | 200 | 137 | 68.50% |
| Travel | 226 | 95 | 42.04% |
| Utilities | 166 | 81 | 48.80% |

Education and Shopping remain particularly weak; overall averages do not fix them.
The JSON report includes complete per-category automatic precision, recall, F1,
support and feature diagnostics for every candidate.

## Complete-pipeline result and verification

The actual no-memory/no-LLM resolver matches the baseline study metrics on all
4,463 validation rows. Automatic assigned accuracy remains **99.49%**, coverage
**17.41%**, overall accuracy **17.32%**, macro F1 **0.253**, errors **4**, and Needs
Review **82.59%**. Suggestions do not change these numbers or count as coverage.
Runtime suggestions also exactly match the selected validation ranking. Exported
JSON inference matches scikit-learn with maximum error **3.55e-15**.

Regression tests cover authentication, non-persistence/no feedback, no LLM calls,
canonical top-3 order, weak/OOV/refund suppression, missing/disabled model, request
validation, and alphanumeric merchant/address handling. Existing memory, consent,
review, CSV, auth and transaction tests remain in the full suite. No schema migration,
production record, private financial-data access, deployment or GitHub push was needed.

Verified: **120 tests passed in 35.43 seconds**; frontend TypeScript and production
build passed (Vite build 8.15 seconds, temporary output folder). Focused undefined-name /
unused-import checks and `git diff --check` also passed.

Changed files in this phase: `app/services/categorization/suggestion_text.py`, `ml.py`,
`app/schemas/transaction.py`, `app/routers/transactions.py`, the frontend transaction
dialog/API helper, `tests/test_category_suggestions.py`, `ml/cold_start_study.py`,
`ml/suggestion_text_model.json`, and repository/model documentation. Automatic model
weights, memory tables, consent logic and deployment configuration were not changed.

Reproduce with backend + training dependencies installed:

```powershell
backend\.venv\Scripts\python.exe backend/ml/cold_start_study.py PATH_TO_PUBLIC_V2_CSV
```

This writes `cold_start/validation.json` and the public-data-only
`suggestion_text_model.json`. It never trains from the private feedback tables.
Meaningful further automatic improvement requires better purpose labels, real Indian
evaluation coverage and permitted transaction metadata—not another threshold chosen
to make the review rate look smaller.
