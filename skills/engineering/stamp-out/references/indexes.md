# indexes

An index costs every write and helps only a query that can use it. Three failures: missing, surplus, and hidden by the way the query is written.

## Signals

- `fk-without-index`: deleting or updating the parent row scans the child table; so does a join from the parent.
- `filter-without-index`: the code compares the column by equality, few rows share a value, and no index starts with it. Usually another condition in the same filter already cuts the rows; it is a candidate when none does.
- `index-covered-by-another`: its columns are the first columns of another btree of the same table.
- `index-no-query-reads`: no filter, join or sort in the code starts with its first column.
- `index-weakly-read`, `index-low-selectivity`: the code names the column, and the index may still be useless to it. Open the places listed: a filter that always comes with a more selective one, a sort after an aggregate, or a value most rows share does not use the index.
- `column-wrapped-in-filter`: a function or cast around the column (`lower(c)`, `c::date`, `c at time zone ...`), often hidden in a helper. The index on the column is out, and the planner guesses the row count.
- `or-with-subquery`: OR between a column filter and an EXISTS on another table. The planner cannot combine indexes across tables and scans.
- `leading-wildcard`: `like '%x%'` needs a trigram index.

## Proof

- `EXPLAIN (ANALYZE, BUFFERS)` with real parameters. On a small local database the planner prefers a scan anyway, so repeat with `set enable_seqscan = off`: if it still scans, the query *cannot* use the index.
- Time old and new SQL alternating, 5 or more rounds each, and compare medians.
- Surplus: name the covering index, or show that no statement in the code, the jobs or the other services that share the database filters, joins or sorts by the column. A local database has no usage counters worth reading. `pg_stat_user_indexes` of production settles it, on the user's request only.
- An index whose only reader is an optional sort or a rare report is still surplus: report it with that reader named, and let the user decide.
- Missing index: the plan reads the whole table and discards most of it (`Rows Removed by Filter`). Create the index inside a transaction on the local database, measure, roll back.
- Missing FK index: name the code path that deletes the parent, and its `ON DELETE` rule. A table that is empty in the local database proves nothing about its real size; read what writes to it.

## Fix

- Wrapped column: compare the raw column with a computed bound (`c >= start_of_day and c < start_of_next_day`). Fix the helper, so every caller gets it. An expression index is for when the expression *is* the lookup, such as search without accents.
- OR with a subquery: collect ids with `union all` of one query per table, then filter by `in`.
- Surplus: drop them in one migration.
- Missing: add the index that starts with the foreign key columns.

## Leave alone

- Unique and primary key indexes, and any index behind a constraint.
- Indexes that a library generates and will generate again (auth schemas).
- A wrapped column when an expression index with exactly that expression exists.
- A foreign key whose parent is almost never deleted and which no query joins from the parent side, such as the author of an audit row.
- A filter that is slow on paper and measures the same: a small table, or another filter that already cuts the rows.

## Lock

A test that runs the catalog queries of `scan.py db` on the migrated schema and fails on a covered index or an uncovered foreign key outside a named list of exceptions. For a hidden index, a test that asserts the plan uses the index with `enable_seqscan` off, or a lint rule against the wrapping helper inside a filter.
