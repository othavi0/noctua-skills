# Full sweep

Covers the whole repository: every page and every query, in one ledger and one report. References: all that `inventory` names.

1. With pages in the stack, do steps 1 to 3 of `slow-site.md` for every template.
2. With a database in the stack, run `$S db` as `slow-screen.md` says, for the whole schema. Read the hottest entry points from the page down to the queries, and count with `$S live` when the application runs.
3. Run `$S code`, the linters the references name, and `$S spread` for what arrived and what left in the last 90 days.
4. Run one `$S batch`, with no filter.

Done when every class has a count, zero included. A part that could not run, such as no browser or no local database, opens the list of what was not exercised.

Start the report with the three to five findings a person would notice, in the order to fix them.
