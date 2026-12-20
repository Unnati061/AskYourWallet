# Deployment recovery — 20 December 2026

The old backend could not start because its database hostname no longer resolved.
No matching Postgres instance remained in the Render account. A new **free** Render
PostgreSQL 17 database was provisioned in Singapore and connected using Render's
private network. Existing JWT and Groq credentials were preserved. Database secrets
are stored in Render environment settings, not this repository.

**Free database expiry: 19 January 2027.** This tier has a 30-day lifetime, not
permanent free retention. Export and migrate before expiry. The free backend may
also sleep after inactivity and take about a minute to wake.

## Data and verification

- Live PostgreSQL migrations reached `d4e5f6a7b890` successfully.
- Added 64 synthetic transactions: October14, November14 and December36.
- Added 28 budgets: 14 each for November and December.
- Repeated hosted seeding added zero transactions/budgets; no existing ledger rows
  were replaced. Data comes only from the static presentation fixture, not private
  local accounts. This does not recover records from the expired database.
- Public backend health, browser-origin CORS and demo login returned HTTP200.
  Observed demo login duration: 2.33s on the warm instance.
- December: money out Rs56,996; money in Rs84,299; net Rs27,303.
  Shopping and Dining exceed their budgets. API queries confirm64 total rows and
  14 December budget statuses.
- Live deployed chat used `get_budget_status` and returned a grounded answer with
  numerical support checks.
- Regression suite:141 passed in38.19s. Frontend TypeScript/Vite build passed locally.

Vercel's automatic Git deployment initially failed with `vite: command not found`:
the Git integration was building the repository root instead of `frontend`.
The project Root Directory was corrected to `frontend` and Build Command set to
`npm run build`. The corrective deployment succeeded. The production frontend still
uses `https://askyourwallet-api.onrender.com/api`, with browser-origin CORS verified.

## Final public browser checks

- Used **Fill in the seeded demo account** on the public Vercel login page and
  reached the authenticated Dashboard showing the expected December figures.
- Transactions loaded the hosted fixture rows; missing categories display a dash.
- Budgets displayed14 categories, including Shopping Rs1,298 and Dining Rs395 over.
- Signed out and signed in again. The app correctly returned to the previously
  requested Budgets page; navigation back to Dashboard worked.
- One browser attempt during the rollout returned a connection error. Subsequent
  browser sign-ins succeeded after backend health was confirmed; this is not a
  promise of uninterrupted service or instant free-tier cold starts.

Demo login: `demo@askyourwallet.app` / `demo12345`. Select **December2026** for the
presentation totals. Older accounts in the deleted database were not recovered;
only the authorized synthetic demo data was installed in this replacement database.

The backend runtime remains free. No paid instance, disk or add-on was purchased.
Temporary external DB access used for verified TLS migrations/seeding was removed;
the deployed backend uses the private database connection.
