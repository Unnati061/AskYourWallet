# Availability investigation and recovery — 21 December 2026

## Observed cause and scope

The public frontend returned HTTP 200. The public API initially returned HTTP 429,
then a diagnostic request timed out. Render reported the service was not suspended,
the latest release was live, and the existing PostgreSQL database was available.
Recent operational logs showed the backend shutting down on 20 December at 19:10 UTC
and starting again on 21 December at 11:51 UTC. After startup, health and demo sign-in
worked; the demo ledger still contained 64 transactions. This is evidence of an
idle/wake availability problem, not evidence that the database was deleted again.
The exact edge reason for the initial 429 was not established.

The frontend had a separate confirmed defect: session restoration cleared the saved
JWT on every failure, including network failures and temporary server errors. Thus a
brief startup problem could also turn into a seemingly lost login. The generic 401
interceptor could invalidate a newer session because of an older request's response.

## Fix

- Read-only session restoration and password credential checks retry network errors,
  timeouts and HTTP 429/502/503/504 with a bounded backoff (up to 90 seconds, at most
  12 attempts). Retry-After is respected; long waits beyond the budget fail clearly.
  Invalid credentials, validation failures and cancellation are not retried.
- Sign-in shows connecting/retrying status instead of immediately reporting a
  failed login during startup. Signup warms the API with a read before submitting
  account creation once. Transaction/import writes are not automatically replayed.
- A transient session-restoration failure retains the JWT and displays a reconnect
  screen with Try again. A 401 invalidates only the token actually rejected, not a
  newer token or an unrelated login-password check. Obsolete restore responses are
  ignored, and unmounted restores are cancelled.
- `GET /api/ready` performs a bounded `SELECT 1` and returns readiness 503 without
  exposing connection details. `/health` remains a liveness endpoint. The Blueprint
  health-check path points to readiness; the hosted service setting must be updated
  only after the endpoint is deployed and verified.

No ledger migration, account reset, database replacement or paid service is part of
this fix. The pending Google sign-in implementation was kept out of this release.

## Verification

- Backend suite: **175 passed in 59.07 seconds** on disposable SQLite.
- Frontend: **15 retry/session-policy tests passed** with simulated time; TypeScript
  and production Vite build passed. Lint exits successfully with existing warnings.
- Disposable browser sandbox: the first login returned a simulated HTTP 429; the UI
  displayed its retry status and then reached Dashboard automatically.
- The same browser was reloaded with two simulated HTTP 503 responses on `/auth/me`.
  It displayed session restoration, then recovered to Dashboard without signing in
  again. Sandbox request counts confirmed the login count did not increase.
- Readiness tests verify successful DB checks, safe 503 on DB errors/timeouts and
  liveness remaining independent of database availability.

Reproduce the frontend policy tests using `npm --prefix frontend test` (Node 22.6+
with TypeScript stripping; Node 24 was used here). Backend commands are in README.
The optional `backend/benchmarks/reliability_smoke.py` harness uses only a freshly
created temporary database, disables Groq, and binds exclusively to 127.0.0.1:8014.
Its fault-control routes are never registered by the production entry point.

## Hosting limitations requiring an owner decision

This fixes application recovery, not the hosting platform's availability contract.
Render's free web service sleeps after 15 minutes of inactivity and takes about a
minute to resume. An indefinite always-on service cannot be promised on that tier.
There is no keep-alive workaround or scheduled traffic generator in this change.

The existing free PostgreSQL database expires **19 January 2027**. Preserving real
users' data beyond that requires an approved in-place paid upgrade or an explicitly
approved migration to a durable database service before expiry. Do not replace it
with another temporary demo database or reseed over real accounts. No paid resource,
new provider account or financial-data transfer was authorized as part of this fix.

Sources: [Render free-tier limitations](https://render.com/docs/free) and
[Render compute pricing](https://render.com/pricing). Always-on infrastructure
removes this idle/wake limitation; it still does not guarantee zero downtime.
