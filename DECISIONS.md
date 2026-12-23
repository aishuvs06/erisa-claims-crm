# Decisions

## Problems in the sample data

| What I found | Example | What the app does |
|---|---|---|
| One claim number written several ways | `1895285`, `0001895285`, `"  001895285"`; `437517a`, `437517A` | Trims, upper-cases and drops leading zeros before matching |
| Same number at different hospitals | `7837256` at H01 and H04 | A claim is hospital **plus** number |
| Several versions of a claim, not in date order | `1895285` at H02, `437517A` at H07 | Newest `created_at` wins, not the last row. All versions are kept |
| One payment listed three times | `PMT-243161`, once in lower case with a space | Counted once: same hospital, claim and reference |
| Two real payments that look like a duplicate | `1930029`: $7,210.63 twice, different references | Both count. Together they equal the expected amount |
| Payment with no claim | $1,500.00 for `7837256` at H02 | Held as "waiting", shown on the dashboard, not counted. Matches itself if the claim arrives, or a person matches it and says why |
| Marked Paid, no money | `3550469` | Kept at In Review and on the work list |
| Fully paid, not marked Paid | `7657979` | Turned to Paid automatically |
| Final denial with a payment | `4275786`, $2,150.00 | Stays closed, with a flag |
| Missing or stand-in received dates | blank, `01/01/1900`, `1999-01-01` | Treated as unknown. The deadline is estimated (below) |
| Date of service after the denial | `5918666`, `4192503`, `3292609` | Flagged. I can't tell which date is wrong |
| Mixed formats | `07/21/2026`, `$27,118.42` | Parsed. Slash dates are month/day/year |
| Payer blank, in capitals, or with spaces | `SUMMIT BENEFITS GROUP`, `8629464` | Merged by name ignoring case. Blank is "Unknown payer" until someone picks one |
| Entry type doesn't fit the note | "Call" that says "Emailed…" (35 like this) | Kept as written. It's someone's record; analysts can correct it |
| Rep promises money | $5,000 on `3601158` | Never counted. Only `payments.csv` is money |
| Patient details in a note | `7738390` | Removed before anything goes to the AI |
| A note that gives an AI orders | `7738390` | Left out of the prompt, and the analyst is told |

Some entries are dated before the claim was denied or created. I kept them: the dates are plausible and nothing depends on the order.

## Business rules

**Deadline.** 180 days from the day the letter was received; the last day still counts. With no received date, I count from the date on the letter. A letter can't arrive before it's written, so the estimate can be early but never late. It says "estimated" until someone enters the real date.

**Whether an appeal is filed.** The files don't say, so I read it from the status: New means not filed, Appealed and In Review mean filed. That's why New can't go straight to In Review, which would hide a deadline. **This is my biggest assumption, and the first thing I'd ask an analyst.**

**Today's list.** Open claims whose follow-up is due or not set, plus unfiled claims within 30 days of the deadline whatever their follow-up. Order: unknown deadlines, then soonest deadline, then most money still owed. Claims past the deadline are in a separate list below, because the time is better spent on claims that can still be saved. The three in the sample also have conflicting dates, so the app says to check the letter first.

**Paid.** Only when payments cover the expected amount. The app sets it, and takes it back if a payment is reversed. Nobody can set it without the money. To accept less, close the claim as a final denial with a reason.

**Reasons.** Required to reopen, to close as a final denial, and to go back to New.

**Hospital's file against our analyst.** The newest claim version is trusted for facts. For status and follow-up, whichever change is later wins. A file never reopens a closed claim and never undoes an appeal someone recorded; the import report says when a status was kept. Blanks in a newer file don't erase known values.

**Corrections.** You can correct your own entries. Imported entries can be corrected by anyone, since their authors have no accounts here. The original is always kept.

**"Today"** is the day in Plano (`APP_TIMEZONE`), not on the server.

## Technical choices

- **SQLite, SQLAlchemy, Alembic.** No setup now. Moving to PostgreSQL means changing `DATABASE_URL`, adding a driver, and testing it there.
- **Money in whole cents**, so totals are exact.
- **Imports are one transaction.** Bad rows are reported, not fatal. Files are recognized by their columns, not their names.
- **Rules are plain functions** in `rules.py`, tested without a web server.
- **Typed end to end.** Frontend types are generated from the API, so a mismatch fails the build.
- **Sessions in the database** with an HttpOnly, SameSite=Strict cookie, so signing out really ends one. Argon2 passwords, a limit on failed sign-ins, and an idle timeout.
- **Audit trail** of sign-ins, imports, changes, and who opened which claim. Logs are JSON with no patient data; search text is never logged.

## AI

The model only writes text. It has no tools, so a note can't make it change anything.

1. The app works out status, balances and totals, and passes them in as facts.
2. Claim numbers, patient references, birth dates, member IDs, phone numbers, emails and names after "patient" are removed. The dashboard sends only totals.
3. Notes that address an AI are left out. The rest are passed as data.
4. The answer is checked. Amounts that aren't in the record, or a claim that it's paid when it isn't, show a warning.
5. If the record changes later, the text is marked out of date.

Limits: the filters use patterns, so an unusual name or a cleverly worded note can get through. That's why steps 1 and 4 don't rely on them. The automated tests use a stand-in model server.

## With more time

- Try the rules with real analysts, starting with how to tell that an appeal was filed.
- Encrypt the database, back it up, and set how long records are kept. All needed before real patient data.
- Roles (who can import, add users, match payments) and single sign-on.
- Run large imports in the background. They hold up the request today.
- Browser tests in CI, error alerts and metrics.
- An audit page. The data is recorded, but there's no screen for it.

## Tools

Built with help from Claude, an AI coding assistant.
