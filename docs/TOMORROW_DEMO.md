# Presentation data — 2 December 2026

Added to the **local** `demo@askyourwallet.app` account, preserving existing rows:
64 synthetic transactions (14 October, 14 November, 36 December), plus 28 monthly
budgets (14 each for November and December). These are illustrative fixture labels,
not evidence of model accuracy. The dated sample includes December 2 for the demo.

Select **December 2026** in Dashboard and Budgets. Existing local startup commands
and login are unchanged. No deployment or GitHub update was performed.

The dedicated Needs Review dashboard banner and Transactions review section have
been removed for a cleaner presentation. Rows without a category show a dash in the
transaction table, and recent transactions omit the missing category. The stored
category stays unresolved; use the pencil button to categorize it. The category filter
remains available; batch controls appear only after selecting transactions.

## Figures before making demo edits

| December figure | Amount |
|---|---:|
| Money out | Rs 56,996 |
| Money in | Rs 84,299 |
| Net saved | Rs 27,303 |
| Shopping | Rs 6,298 / Rs 5,000; Rs 1,298 over budget |
| Dining | Rs 2,595 / Rs 2,200; Rs 395 over budget |
| Transport | Rs 2,190 / Rs 2,500; 87.6% used |
| Groceries | Rs 4,625 / Rs 6,500; Rs 1,875 left |

The application currently includes outgoing transfers in money-out totals and
incoming refunds in money-in totals. These are cash-flow figures, not pure
consumption or earned-income figures. Explain the Transfer and refund examples
accordingly. Pending expense rows are already included in totals.

## Suggested flow

1. Show salary/freelance income, rent, utility bills, groceries, dining, transport,
   shopping, healthcare, subscriptions, insurance, education, personal care,
   donation, cinema and train booking. October/November populate the trend chart.
2. Open Budgets. Shopping and Dining are over; Transport, Housing and Utilities
   are close to their limits; other categories have room remaining.
3. Filter **Needs review**: five rows intentionally remain unresolved—personal UPI,
   bare Amazon order, refund, ambiguous IMPS payment and PayPal reference. A blank
   category is pending, distinct from the explicitly categorized bank fee in Other.
4. Edit an uncertain row and choose a category. Explain suggestions are advisory
   and consent for global training is off. Show bulk confirmation only for selected
   rows whose intended demo category you can justify; do not bulk-label unlike rows.
5. Demonstrate private memory with a new **synthetic** example: enter
   `UPI/111111/AMAZON GROCERIES`, amount Rs 100, expense, explicitly choose Groceries,
   and leave remember-context checked. Then add `UPI/222222/AMAZON GROCERIES` with
   Auto. The normalized purchase context can reuse your confirmation; bare Amazon
   does not identify the basket. These two additions change the dashboard totals.
6. Ask chat before adding/editing amounts:
   - “What did I spend in December 2026? Give the category breakdown.”
   - “Which budgets are over their limits in December 2026?”
   - “How much of my Groceries budget remains in December 2026?”
   - “Show my Healthcare transactions in December 2026.”
   Expand the lookup trail and explain the limits of numerical support checks.

No user feedback or merchant preferences were fabricated by the data loader.
Existing ledger rows, existing budget limits, passwords and other accounts were
not changed. The loader only adds missing tagged fixtures and missing monthly
budget slots; rerunning it does not duplicate entries or undo live demo edits.
Do **not** run `seed.py` to restore this presentation—it replaces demo data.

Additive loader, only if needed again, from the backend directory:

```powershell
.\.venv\Scripts\python.exe seed_presentation_demo.py
```

By default this loader refuses hosted databases and unexpected local SQLite targets.
An explicit `--hosted` flag is available for an authorized Render PostgreSQL demo
deployment; it still writes only the demo account and adds missing tagged fixtures.
Data is already installed locally; no loader command is needed for the presentation.
