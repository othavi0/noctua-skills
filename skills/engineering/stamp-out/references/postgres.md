# Postgres

## Proof

Use the values the application sends. A literal and a parameter can get different plans, so run partial, expression and prefix-`like` cases with the literal.

- **Plan**: `explain (analyze, buffers)`. Pages read is the number to report; time supports it, as a median of 5 alternating rounds.
- **"No index can serve this"**: a small local table is scanned anyway, so repeat with `set enable_seqscan = off`. Still a sequential scan means the query cannot use one.
- **"This index is not needed"**: inside a transaction, `drop index`, run every reader the scan listed, roll back.
- **Same answer**: old `except all` new, and new `except all` old, both empty, for every key in the data. Plain `except` hides a repeated row. Compare the order too when the caller depends on it.

### Counting what really runs

`$S live` reads plans from `auto_explain` and needs no restart. Check the database name and size that `$S db` prints: a tunnel to production also answers on localhost. Work on a throwaway copy, as a superuser: the log holds real parameter values, so delete the copy and the log at the end.

```sql
create database stamp_out_live template dev;  -- fails while dev has sessions: restore a local dump instead
alter database stamp_out_live set session_preload_libraries = 'auto_explain';
alter database stamp_out_live set auto_explain.log_min_duration = 0;
alter database stamp_out_live set auto_explain.log_analyze = on;
alter database stamp_out_live set auto_explain.log_format = 'json';
```

Point the application at it, open one hot page with a list of 5 and again with 50, and feed only that stretch of the log to `$S live`. Without superuser, turn on the driver's query log and count by statement.

## Verdict by signal

| Signal | Default | Turns on |
|---|---|---|
| `index-covered-by-another` | finding | A library that generates its own schema will create it again: exception, named |
| `invalid-index` | finding | Creation still running |
| `fk-without-index` | finding when the code deletes the parent or joins from it | An audit author nobody deletes: exception. Served "by skip scan" of a composite index: recheck, below |
| `index-no-query-reads` | finding | Another service, job or report that shares the database |
| `index-low-selectivity` | finding | A query that asks for the rare value alone: then a partial index is the fix |
| `index-beside-a-better-one` | finding | The plan combines both and reads fewer pages |
| `index-weakly-read` | open each place listed | A filter behind a function, `like '%x%'` or a sort after an aggregate cannot use it |
| `filter-without-index` | exception when another condition already cuts the rows | The plan shows many `Rows Removed by Filter` |
| Not in the script: a filter, an order and a `limit` with no index in that order | finding when the plan sorts or scans all to return a page | One index on the equality columns, then the order columns, returns the page without a sort |
| `column-wrapped-in-filter` | finding, also where the column has no index: the function runs on every row and hides the row count from the planner | An expression index with exactly that expression |
| `or-with-subquery` | finding | Both sides are on the same table |
| `leading-wildcard` | exception on a small table | Large table and no trigram index |
| `offset-over-computed-columns` | finding when `loops` on the SubPlan is offset plus limit | The planner computes them only for the returned rows, or nobody goes past page 2 |

**An index with an optional reader** (a report sort, a rare filter): run that reader with and without it. Plan ignores it: finding. Plan uses it: settle as `owner`, with the pages it saves beside its size and the WAL it adds to a write.

**Skip scan** (18 and later) serves a column in second place only while the first column has few distinct values. Measure the parent delete at today's count and at ten times that, and report the size where the exception stops holding.

## Fix

- Wrapped column: compare the raw column with a computed bound (`c >= start and c < next_start`). Fix the helper, so every caller gets it.
- OR across tables: `union all` of one id query per table, then filter by `in`.
- OFFSET: pick the page of ids in an inner query with a unique tie-breaker, compute the columns outside, repeat the order. Keyset paging when nobody jumps to page N.
- Surplus and invalid: drop in one migration, with `set local lock_timeout`. First run every sort that a report or an export builds from a list of columns, both directions, with its `limit`: that reader has no fixed place in the code. When the plan uses the index there, it is `owner`. `concurrently` takes one index per statement and fails inside a transaction, where Drizzle and most tools run migrations: on a large table, run it outside the migration.

## Lock

A test on the migrated schema that runs the covered, invalid and foreign-key queries of `scan.py` against a named list of exceptions. For a hidden index, a test that the plan uses it with `enable_seqscan` off.
