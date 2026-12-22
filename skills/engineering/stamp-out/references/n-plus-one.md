# n-plus-one

One query per item: the count grows with the list. `Promise.all` hides the latency and keeps the cost, and it takes one pool connection per item.

## Signals

- `query-per-item`: an awaited query, or a call that reaches one, inside a loop. The evidence shows the call chain.
- `query-per-item-parallel`: the same inside `Promise.all`, `allSettled` or `join_all`.
- `-write`: the loop writes.
- `offset-over-computed-columns`: subqueries or computed columns in the select list of a query paged by OFFSET. The database computes them for the skipped rows too, so page 40 costs 40 pages.

## Proof

- Count the queries at two list sizes (say 5 and 50) with the driver's logger, or the difference of `calls` in `pg_stat_statements`. The class is real when the count follows the size.
- For OFFSET, `EXPLAIN (ANALYZE, BUFFERS)` of a deep page: `loops` on the SubPlan equal to offset plus limit is the proof. Compare the time of page 1, 10 and 40.
- Say how long the list gets in real data. A list that never passes 3 items has no cost to report.

## Fix

- Read: one query with `= any($1)` or `inArray`, then group in memory with a Map. A join or a lateral join when the shape allows.
- Write: one multi-row insert, or one update from a values list.
- Call to a function that queries: give that function a version that takes the list, move every caller to it, delete the single-item one if nobody is left.
- OFFSET: choose the page by id in an inner query, compute the columns only for those rows, repeat the order outside. Keyset paging when nobody jumps to page N.

## Leave alone

- A short fixed list of *different* queries (`Promise.all([a(), b(), c()])`).
- Writes that must stop at the first failure, take locks in order, or report per item. This covers the write only. A permission check or a read inside the same loop belongs in one query for the whole list, before it, so open the function the loop calls: if it reads per item, it is a finding, savepoint or not. A cap of 200 items is 200 queries, not a short list.
- An external API with no batch endpoint: bound the concurrency instead.
- A one-off script or a nightly job where the total time does not matter.
- Chunks: a loop over batches of 500 is the fix, not the problem.

## Lock

A test that counts queries for a list of 2 and of 20 and expects the same number. A lint rule for `await` of a data-layer call inside a loop, when the data layer has recognisable names.
