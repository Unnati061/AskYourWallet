# Controlled demo checklist

Use only a fresh synthetic local account. Do not use real bank statements or make
claims of real Indian accuracy. The verification account is disposable and is not
available in the normal database. A seeded demo account may already contain other
transactions, so the exact figures below require an otherwise empty account.

## Before presenting

- Open the project in VS Code. From the project root start the backend with
  `.\backend\run-dev.cmd` and frontend with `npm --prefix frontend run dev` in
  separate terminals. Keep both running; open the localhost URL Vite prints.
- Register a separate local demo account. Select **November2026** on dashboards/
  budgets because the supplied fixture uses that period.
- Confirm Settings reports Groq configured if presenting live chat. Never display
  `.env`, keys or access tokens. Provider availability can change; ordinary ledger,
  review and budget features work without Groq.
- Keep [verification results](FINAL_VERIFICATION.md) and the
  [architecture/benchmarks](ENGINEERING_RESULTS.md) ready for technical questions.

## Suggested demonstration order (about 8–10 minutes)

1. **Import and context, two minutes.** Transactions -> Import CSV ->
   [demo_transactions.csv](verification/demo_transactions.csv), once.
   Expect eight imports/four needing review. Show Costco Pharmacy ->Healthcare,
   Costco Gas ->Transport and SWIGGY INSTAMART ->Groceries. Explain why merchant
   purpose outranks a generic retailer name. Four pending rows are intentional.

2. **Honest uncertainty and efficient review, two minutes.** Filter Needs review.
   The two `zzqx fixture` purchases are fictional meals whose category we know for
   the demo; select both, choose Dining, explicitly confirm. Review AMAZON GROCERIES
   as Groceries. Explicitly choose Other for the refund fixture when demonstrating
   the difference between unresolved and user-confirmed Other. These human choices
   demonstrate workflow, not model accuracy. Pending count should now be zero.

3. **Top-3 hints and keyboard, one minute.** Add transaction; type
   `grocery supermarket` and leave category Auto. Expect advisory Groceries first,
   possibly Healthcare/Subscriptions as weaker alternatives with limited evidence.
   Point out that model associations do not prove basket contents. Alt+1 fills the
   first suggestion; it does not save. Cancel this preview to preserve totals, or
   supply an amount and Ctrl+Enter to demonstrate explicit saving (totals will change).

4. **Personalized memory, one minute.** With remember-context enabled when confirming
   AMAZON GROCERIES, add an expense dated10 November2026, amount25, description
   `UPI/987654/AMAZON GROCERIES`, category Auto. Expect Groceries despite the changed
   reference. Explain that memory is exact normalized purchase context plus direction,
   private to this account, not every purchase from Amazon. Bare Amazon remains ambiguous.

5. **Explainable financial totals, one minute.** Dashboard November2026 should show
   expense₹700.50, income₹5,000 and net₹4,299.50 if only the steps above were saved.
   Set a Groceries budget of₹300 for November2026; expect₹255 spent,₹45 left,85% used.
   Category and monthly views reconcile; reviewing changes categories, not amounts.

6. **Database-backed AI, one minute.** Ask “What was my total spending in November2026?”
   and “What is my Groceries budget status in November2026?” Expand lookup trails.
   Expect₹700.50 total and₹255/₹300/₹45 budget figures. Demonstrate a Healthcare
   transaction query (₹125.50). Labels distinguish successful lookups, numerical
   support and deterministic fallback. Explain that these checks reduce unsupported
   numbers but do not prove hallucination-free interpretation. If Groq is unavailable,
   show the clear disabled/error state and use the saved synthetic verification evidence.

7. **Privacy and control, optional final minute.** Training consent starts off; opting
   in is separate from private memory. The correction-history/consent endpoints are
   API controls, not a claim of a new dedicated frontend history screen. Sign into
   another synthetic account to show its separate ledger. Use Forget preferences only
   in the disposable demo account; explain that ledger categories remain unchanged
   while future ambiguous imports may need review again. This clears feedback too.

## Interview talking points

- Keep rules and the compact classifier selective; show users uncertainty instead of
  silently treating it as Other. Private feedback improves repeat contexts without
  training globally on private records.
- Heavier embedding retrieval was evaluated and rejected when reliable coverage fell.
  Report synthetic accuracy, coverage, errors and review rate together.
- Profile first: per-import caching, SQL aggregation and indexed preference lookup
  produced measured gains without Redis, queues or microservices.
- Groq selects read-only tools; authentication, schemas and deterministic SQL own
  access and calculations. Numerical support checks have documented semantic limits.
- Say “verified controlled local demo.” Live PostgreSQL and real Indian benchmark
  performance remain unverified; avoid describing this as production-certified.
