# Precision-first pipeline refinement — 26 November 2026

Follow-up: [REVIEW_WORKFLOW.md](REVIEW_WORKFLOW.md) documents the final calibration check
and review UI. The policy remains unchanged; runtime abstentions now store NULL/Needs Review
instead of Other. Historical tables below count unresolved rows under the old Other label.

## Decision and architecture

Automatic expense categorization now uses conservative context rules, then one
existing TF-IDF / Multinomial Naive Bayes bank model with a **0.99** acceptance
threshold, then the existing optional manual-entry LLM fallback. CSV stays offline.
The household classifier is no longer executed by application categorization or
health checks. Its artifact and inference functions remain only for reproducing
historical experiments. Maintaining two active classifiers was not justified.

Explicit categories still win. Existing income handling, APIs, authentication,
database schema and deployment configuration are unchanged. No existing records
were reclassified. No deployment or GitHub push was performed.

Rules now examine specific service context before broad merchant names:
Costco Pharmacy -> Healthcare; Costco Gas -> Transport; explicit PayPal transfers
-> Transfer; PayPal merchant payments keep their spending context. Numbered street
addresses are stripped and street-suffix matches are suppressed. Unknown payment
recipients are not assumed to identify a spending purpose. Generic department-store
names no longer automatically identify basket contents. A small whitelist retains
narrow-purpose merchants and services. The broad rules helper remains available
for custom-rule use and historical audit; runtime uses `categorize_safely`.

This is stricter than the previous application: Walmart and Netflix alone may
abstain rather than force a grocery/entertainment label. Mobile recharge now uses
Utilities rather than the old dataset's Subscriptions label. These behavior changes
are intentional and regression tests assert them. Unknown manual entries may still
reach the optional LLM; no precision claim here covers live LLM answers.

## Validation-only selection

No model was retrained. The bank model still uses the original 9,823 training rows.
The existing 4,463-row validation partition compared 51 policy/threshold combinations:
broad rules alone; bank alone; broad/conservative/context rules before or after bank;
and legacy classification unrestricted or limited to short non-processor descriptions.
Thresholds: .80, .90, .95, .98 and .99. All candidates and scores are in
`selection.json`. Reliability target: >=95% observed precision among non-Other
assignments, then maximize coverage, then prefer fewer stages on a tie. The target
was an engineering acceptance criterion, not an externally guaranteed SLA.

The selected conservative-rules -> bank (.99) policy achieved **99.49% assigned
accuracy**, **17.41% coverage**, **17.32% overall accuracy**, and **0.253 macro F1**
on validation. Broader rules and legacy variants offered more assignments but failed
the precision target. An early subset of candidates did not meet the target; additional
conservative rule policies were developed on validation before final data was opened.
This iterative validation is itself susceptible to overfitting; final results matter.

## Previously uninspected final file

The earlier 4,097-row v2 test set was already inspected and is **not** an untouched
test. Its metrics below are a regression comparison, not independent confirmation.

A separate external file was downloaded and hashed before opening its rows:
https://huggingface.co/datasets/DoDataThings/us-bank-transaction-categories
(`transactions-synthetic.csv`, v1).
SHA-256: `52e981969f2fecfb51d8f7f3cbacd74b0bdd6ecbb746241b52bf369de6bcd376`.
After the policy was frozen using validation, that file was opened and normalized.
Fees and Income were excluded, conflicting normalized labels removed, and duplicates
collapsed as in the development data. From 5,935 eligible unique descriptions, all
normalized-description overlaps with the entire v2 development file and first-token
group overlaps with model training were excluded, leaving **1,944 rows / 194 groups**.
It was not used for threshold or precedence selection. The selected policy was not
changed after its evaluation. It is now consumed and cannot serve as untouched data
for future tuning. Replay after evaluation checked actual runtime parity only.

Important: this is another **synthetic file from the same publisher/generator family**.
Exclusions do not guarantee merchant-alias separation or independent template design.
It is not real Indian banking data and does not establish real-world accuracy.

| Metric | Previous pipeline | Selected pipeline |
|---|---:|---:|
| Overall accuracy (abstentions count as misses) | 27.37% | 22.12% |
| Macro F1 over the 14 ground-truth categories | 0.359 | 0.261 |
| Non-Other coverage | 45.16% | 22.74% |
| Other rate | 54.84% | 77.26% |
| Accuracy among assigned categories | 60.59% | 97.29% |

This reduces wrong automatic assignments from **346 to 12**, while correct assignments
fall from **532 to 430**. It trades recall for reliability; it does not solve low coverage.
The 0.99 model score is not a calibrated correctness probability. Whole-pipeline
assigned accuracy, rather than model confidence alone, is the evaluation criterion.

### Final per-category results

| Category | Rows | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| Dining | 186 | 1.000 | 0.134 | 0.237 |
| Education | 99 | 1.000 | 0.020 | 0.040 |
| Entertainment | 197 | 1.000 | 0.015 | 0.030 |
| Groceries | 118 | — | 0.000 | 0.000 |
| Healthcare | 156 | 1.000 | 0.538 | 0.700 |
| Housing | 100 | 1.000 | 0.140 | 0.246 |
| Insurance | 216 | 1.000 | 0.519 | 0.683 |
| Personal Care | 123 | 1.000 | 0.057 | 0.108 |
| Shopping | 64 | — | 0.000 | 0.000 |
| Subscriptions | 157 | 1.000 | 0.038 | 0.074 |
| Transfer | 138 | 0.912 | 0.826 | 0.867 |
| Transport | 84 | — | 0.000 | 0.000 |
| Travel | 125 | 1.000 | 0.176 | 0.299 |
| Utilities | 181 | 0.976 | 0.227 | 0.368 |

Dash means no assignments (precision undefined; the machine-readable report uses
zero_division=0). Small accepted samples do not justify interpreting 1.000 as a
guarantee. Gifts & Donations and Income were not tested in this expense benchmark.

On the **previously inspected** 4,097 rows, assigned accuracy rises 69.74% -> 95.03%,
coverage falls 53.40% -> 24.04%, Other rises 46.60% -> 75.96%, overall accuracy falls
37.25% -> 22.85%, and macro F1 falls 0.466 -> 0.316. Full per-category metrics for
both evaluations are in `final_evaluation.json`.

## Verification and reproduction

**92 tests passed in 32.37 seconds**, using in-memory SQLite for API tests. Includes
create/edit/import, explicit overrides, health, threshold rejection, missing-artifact
abstention, no legacy invocation, department context, PayPal handling, address false
positives, and existing auth/dashboard/budget tests. Test expectations for intentional
categorization changes were updated. Actual CSV/manual-no-LLM predictions match the
selected policy on all 1,944 final rows. No user database or production service was used.

With backend and training dependencies installed, from project root:

```powershell
backend\.venv\Scripts\python.exe backend/ml/refine_pipeline.py --csv PATH_TO_V2_CSV
# Freeze selection.json before the following call; do not tune on these results.
backend\.venv\Scripts\python.exe backend/ml/refine_pipeline.py --csv PATH_TO_V2_CSV --final PATH_TO_V1_CSV
```

`selection.json` contains every candidate. `final_evaluation.json` contains hashes,
counts, before/after metrics, per-category performance, and runtime parity assertion.

Next improvement should use independently labelled real Indian descriptions and
merchant/account/time-separated evaluation. Review uncertain cases rather than
lowering thresholds to force assignments. Architecture changes are not required.

Interview explanation: “We removed a household model that confidently misread bank
descriptions. Specific transaction purpose now wins over broad merchant names. One
local text classifier handles remaining clear cases; it abstains when evidence is
weak. This greatly reduces wrong automatic labels, but needs more real labelled
Indian data to improve recall safely.”
