# TypeScript data access

## Proof

Count statements with a list of 5 and of 50 (`$S live`, or the logger of Drizzle, Prisma or the driver). The class is real when the count follows the size. State how long the list gets in real data and the time it costs at that size.

## What goes wrong

- **The loop calls a function that reads.** Open it, including the permission check. A write that must stay per item (savepoint, lock order, one result per item) excuses the write only: the read beside it becomes one query for the whole list, before the loop. Rows that need a lock keep it: `for update` in that one query. A cap of 200 items is 200 queries.
- **`Promise.all` over a list** hides the latency and keeps the cost, and the items compete for the connection pool.
- **An async component per row** is a query per item that no loop shows.
- **Prisma 7**: `findUnique` calls in the same tick are batched when `where` and `select` match; `findMany` calls are not. `relationLoadStrategy: "join"` is a preview feature.
- **Rows loaded to be counted, filtered or sliced in memory**: `count`, `where` or `limit` in the query. When the rows are used too, one load is right.
- **Awaits in a row that do not depend on each other**: start them together. Keep the order when the first is an access check, when they share a transaction or connection, or when a failure must stop the second.

## Fix

- Read: one query for the list, grouped by a `Map`. Statements accept 65,535 parameters, so a long list goes as one array, `= any($1)`, and not as `inArray`.
- Write: a multi-row insert, or an update from a values list, in chunks.
- Give the function a version that takes the list, move every caller, delete the single-item one when nobody is left.

## Leave alone

A fixed list of different queries; chunks of a long list; retries; a cursor that needs the previous page; an external API with no batch endpoint, with bounded concurrency; one-off scripts.

## Lock

A test that expects the same number of statements for 2 items and for 20. `no-await-in-loop` (ESLint, Oxlint) where the repo runs one of them; every suppression says why, and the suppressed places are candidates too.
