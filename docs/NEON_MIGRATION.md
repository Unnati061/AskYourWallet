# Free PostgreSQL migration — 21 December 2026

The active hosted database is **Neon Free PostgreSQL 17 in AWS Singapore**. The
Render API stays on its existing free service, and the frontend URL is unchanged.
No paid plan, card, optional Neon service or new authentication provider was enabled.
Local development still uses SQLite and the same two startup commands.

## Preservation and cutover

- The destination was confirmed empty and on the organization's $0 Free plan.
- PostgreSQL 17 client tools were downloaded from EDB and their published SHA-256
  checksum verified. A custom-format `pg_dump` backup copied schema and data.
- The API was paused during the final copy. Source data fingerprints were checked
  before and after backup and again before switching, so concurrent app writes
  could not silently disappear during the copy.
- `pg_restore` ran transactionally, failing on errors. Old provider object ownership,
  grants and comments were not transferred; the destination role owns the objects.
  Application table contents, primary/foreign keys, constraints and indexes were
  compared between source and target.
- All six public application tables matched row-for-row via deterministic content
  fingerprints: `users`, `transactions`, `budgets`, `merchant_preferences`,
  `category_feedback` and `alembic_version`. The account IDs and password hashes
  were preserved exactly. No account resets, reseeding, recategorization or consent
  changes were used. Private record contents and credentials are not in this report.
- The application was tested against the restored Neon data before activating it.
  Only `DATABASE_URL` and the provider health-check path were changed; the JWT key
  and other application credentials were preserved.
- The old Render database remains intact and **write-fenced** to avoid divergent
  records if an old process accidentally reconnects. Its temporary external access
  allowance was removed after migration. It remains subject to its original
  19 January 2027 expiry and is no longer the active database.

## Runtime compatibility

Standard Neon URLs use SQLAlchemy's asynchronous **psycopg 3** dialect. It supports
the supplied libpq TLS/channel-binding parameters without dropping them. Connections
require hostname/certificate verification using certifi CA roots and required channel
binding. Existing Render URLs still use asyncpg; SQLite is unchanged.

Postgres pooling is bounded to three retained connections plus two overflow connections,
with pre-ping and five-minute recycling for connections invalidated by idle suspension.
Alembic uses the same connection options. Windows Alembic selects a compatible selector
event loop for psycopg; the default local SQLite workflow needs no extra setup.

The platform health-check path is `/health` (liveness). `/api/ready` remains a database
readiness endpoint for explicit checks and signup startup handling. Continuous platform
health checks must not issue database queries that prevent free compute from sleeping.

The Blueprint now accepts an externally supplied `DATABASE_URL` instead of provisioning
another expiring Render database. No credentials or database host/password are committed.

## Checks

- **178 backend tests passed** on disposable SQLite, including Neon URL selection,
  strict TLS/channel binding, bounded pools, legacy connections and existing features.
- Live Neon SQLAlchemy connectivity and restored application routes were exercised.
- Before cutover, sign-in returned the same user UUID; ledger counts, dashboard
  summary and every demo budget matched the original API response. A synthetic import
  preview categorized rows correctly without inserting records.
- After cutover, a pre-migration login token still authenticated the same user.
- Hosted fresh sign-in, ledger totals, dashboard summary and all demo budgets matched
  the baseline. A password-protected synthetic SBI-style Excel preview succeeded
  without writing records. A demo account could not access another account's
  transaction (404). The original database's external access allowance is closed.
- The migration keeps a private local backup outside the repository, encrypted with
  Windows DPAPI for the current Windows user. Encryption was round-trip verified
  before removing the plaintext dump and temporary connection files. Backup files
  must not be uploaded to GitHub or public documents.

## Rollback and free-tier limits

The old database is a point-in-time fallback, not a second active writer. If Neon has
accepted new writes, **do not simply switch back**: pause writes and reconcile/copy
the new data first. The old source's `default_transaction_read_only` database setting
must be explicitly reset only during a controlled rollback. Keep the verified backup
and migration manifest private.

Neon's Free plan has usage/storage limits and compute scales to zero when idle. It
does not give this production branch a fixed 30-day lifetime; the console showed its
expiry as Never. This is not a guarantee of unlimited capacity or uninterrupted service.
The free Render backend still sleeps after inactivity; the deployed bounded retry and
session-preservation behavior handles temporary startup failures. No keep-alive traffic
generator or paid always-on resource was added.

References: [Neon plans](https://neon.com/docs/introduction/plans),
[PostgreSQL migration procedure](https://neon.com/docs/import/migrate-from-postgres),
[Render free-service limits](https://render.com/docs/free).
