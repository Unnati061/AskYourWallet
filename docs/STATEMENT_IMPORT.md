# Excel and CSV bank statement import

Release: native Excel/CSV preview and confirmation, implemented and verified locally on
20 December 2026. Hosted operation requires this release on both the API and frontend.

## User workflow

1. Sign in to your own account. The shared demo account is unsuitable for private statements.
2. Open **Transactions → Import statement** and select the bank's original `.xlsx`, `.xls` or `.csv` export (up to 5 MB).
3. For a protected Excel workbook, enter its existing file-opening password in the dialog. Do not share it in chat. This is the bank's document password, not your banking login password.
4. Click **Preview statement**. Check the worksheet, date order, money in/out totals, sample rows and skipped-row warnings.
5. Click **Import N transactions** to save all valid rows. If any rows are skipped, explicitly acknowledge the warning first. Cancel saves nothing.

Recognized SBI-style tables are detected below introductory account-information rows. Separate
debit and credit columns determine direction; the balance column is never automatically used as
a transaction amount. Indian day/month/year dates are the default. Excel date cells are supported.
If detection fails, worksheet, header row, date order and column mapping can be adjusted in the
dialog. Positive single-amount columns without direction require an explicit choice; the parser
does not assume an entire statement is income.

## Implementation

`POST /api/transactions/import/preview` is authenticated and makes no database writes. It
returns the first 20 valid rows, totals for all valid transactions, selected table settings and
up to 20 skipped-row reasons. Excel uploads use openpyxl for OOXML and xlrd for legacy binary
workbooks. msoffcrypto-tool opens supported encrypted Office files using the supplied password;
password recovery or guessing is not performed. CSV uses the same preview/table parser.

Confirmation posts the original file, password, resolved settings and preview fingerprint to
the existing `POST /api/transactions/import`. The server reparses the file and rejects changed
file/settings or unacknowledged skipped rows before saving. The fingerprint is a consistency
check, not authorization, duplicate detection or a guarantee of identical categories if the
user's preferences changed between requests. Existing direct CSV API clients remain compatible
with their original import behavior; the app uses the new preview flow for all formats.

Offline rules, Indian narration handling and the existing selective classifier categorize the
rows without per-row LLM requests. The user's own contextual merchant preferences are applied
in both preview and insertion. Unresolved categories remain nullable; import does not fabricate
categories, create confirmation feedback or opt users into training. Existing transaction,
authentication, memory and database APIs remain intact. No database migration is needed.

Money in/out is cash direction, not an assertion of earnings or purchase purpose. Unmatched
credits are not automatically `Income`: salary/payroll/pension/dividend/interest-credit evidence
is required for that fallback. Explicit self transfers and the user's own confirmed preferences
still apply. Names, UPI rails and SBI's `DEP TFR` / `WDL TFR` wrappers cannot reliably distinguish
rent, a gift, loan repayment, a purchase or a personal transfer. Unknown entries remain
unclassified, and the editor supports choosing the actual purpose without changing direction.
Unknown incoming receipts also do not receive a misleading Income-only suggestion. This
policy applies to future Excel/CSV imports and create/automatic recategorization paths; it does
not rewrite previously imported records or change dashboard cash-flow arithmetic. Previous
benchmark results are historical and do not measure this policy change on real statements.

## Privacy and processing limits

- Passwords stay in dialog memory only until close/success and are sent to this app's API over HTTPS on the hosted app. They are not stored in the database, browser storage or application logs.
- The parser processes file buffers in memory and does not retain original files. Multipart middleware may temporarily spool uploads to disk during a request; uploads are closed after reading. Imported transaction rows are persisted only after confirmation.
- Files, passwords and full statements are not sent to an LLM by this import flow. Existing financial chat uses scoped ledger lookups separately.
- Input limit: 5 MB; expanded workbook limit: 30 MB; maximum 20 worksheets, 100 columns and 10,000 table rows. Headers must appear within the first 60 rows. Excessive workbook/encryption metadata is rejected.
- Excel formulas are not executed. Cached formula values may be missing; inspect the preview/skipped-row report.
- Files are reparsed on confirmation. Repeated imports **can create duplicates**; the preview warns explicitly.

## Verified results — 20 December 2026

- Entire backend suite: **162 passed in 41.27 seconds** on disposable SQLite, including 21 new statement-import cases. No private statement or live AI service was used.
- Real generated password-protected `.xlsx` fixtures: missing password, wrong password and successful opening tested. Plain `.xlsx` and actual legacy `.xls` tested.
- Synthetic SBI-style workbook: introductory rows, a nontransaction worksheet, debit/credit columns, balance exclusion, Excel dates and Indian date strings tested.
- Preview without writes, authenticated access, user-isolated memory, stale preview rejection, skipped-row acknowledgment and importing more rows than the 20-row sample tested.
- Browser flow against a disposable local account: missing/wrong password errors; correct password; preview of 3 transactions (Rs. 350.25 money out, Rs. 5,000 money in); explicit import; correct ledger categories/dates/amounts; dialog reset after success.
- Frontend TypeScript and production Vite build pass after the UI changes.
- Frontend lint exits successfully with no errors; React warnings remain, including the dialog's close-state reset effect.
- Production records were not used for these checks. These fixtures validate parser behavior, not categorization accuracy on real bank data.

To reproduce backend checks, install `backend/requirements-test.txt` (includes xlwt only for
generating test `.xls` files), then run the root README's pytest command. Runtime Excel
dependencies are in `backend/requirements.txt` and are already installed in this workspace.
The normal two-command development workflow is unchanged.

## Remaining limitations

Receipt-purpose correction verification (20 December 2026): **172 backend tests passed in
43.96 seconds**, including 10 new synthetic purpose cases; TypeScript/Vite production build
passes and lint has no errors (existing React warnings remain). Tests check unknown person
receipts, earnings evidence, explicit self transfers, refunds, Excel/CSV agreement, preserved
direction, non-persisting preview, explicit correction and reuse of private contextual memory.
Ordinary categorization tests disable the live provider by default, and the API success-path
test uses a controlled provider response. These are correctness tests, not accuracy measurements
on private statements. No imported production rows were rewritten by this correction.

PDF, OCR, `.xlsb`, `.xlsm` and HTML files disguised as `.xls` are not supported. Use the bank's
Excel export. Encrypted `.xlsx` was tested with a generated Office-compatible fixture; not all
Office encryption variants or encrypted legacy `.xls` files have been validated. No actual SBI
statement was provided or inspected, so support for every SBI export layout is not claimed.
Unknown tables require in-app mapping. The preview samples the first 20 valid rows; check
overall totals and warnings before confirming the full file. No new ML accuracy claim is made.
