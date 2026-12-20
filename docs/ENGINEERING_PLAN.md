# Product engineering audit and prioritized plan

Scope: local implementation only; no paid services, private-data inspection, push,
deployment or production writes. Preserve all existing work and consent boundaries.

## Audit findings

1. Chat currently silently drops invalid date filters and substitutes the current
   month; malformed JSON becomes `{}`. Tool errors still make `grounded=true`.
   There is no answer-number check, per-turn repeated-call cache or explicit provider
   timeout. Transaction-list totals are sums of a limited page and can be mistaken
   for full totals. These are reliability problems, not prompt-writing problems.
2. CSV parsing repeats date parsing, category inference and merchant extraction for
   identical descriptions inside `iterrows`. Its synchronous CPU work runs on the
   event-loop thread. Manual writes load every preference for the owner rather than
   using the existing unique owner/context index.
3. Dashboard and trend tools load every historical amount into Python for monthly
   grouping. SQL aggregation can return at most months × directions instead.
4. Review is one row at a time. Suggestions have no evidence explanation and there
   is no transactional bulk confirmation. Matching-context preferences can conflict
   with an older transaction's saved category without surfacing that disagreement.
5. Prior ML comparisons do not establish strong cold-start generalization. New
   experiment: embedding-neighbor retrieval with purity/similarity abstention,
   evaluated on validation with fitting/calibration/test kept separate. No new
   public/private dataset will be used without provenance/usage-rights evidence.

## Priority and hypothesis

P0: fail-closed tool validation, genuine successful-lookup grounding, numerical
support checks and bounded provider calls. Verify with adversarial/mock tool tests.
P1: baseline synthetic profiles, per-import memoization, off-thread parsing, indexed
memory lookup and database monthly grouping. Keep only measured gains/parity.
P1: bounded all-or-nothing bulk review, owner isolation, explicit save/consent,
keyboard selection and transparent suggestion evidence. Verify API integration.
P2: retrieval experiment, reproducible evaluation manifests, latency/resource
measurements. Reject approaches that miss reliability or add unjustified complexity.

Baseline fixture/measurements: `backend/benchmarks/product_benchmark.py --label before`.
Results are synthetic, warm-cache and in-memory, not real financial performance.
Final outcomes, test limitations and interview explanation will be recorded separately.
