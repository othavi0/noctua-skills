# Rust

Run clippy with the lints that need types, and add the hits:

```
cargo clippy -- -W clippy::await_holding_lock -W clippy::large_futures -W clippy::redundant_clone -W clippy::needless_collect -W clippy::format_push_string
```

`redundant_clone` and `needless_collect` are nursery lints: read each hit. An allocation is a finding only where a profile or a benchmark of a hot path shows it.

- **sqlx in a loop**: `= any($1)` with a slice; insert with `select * from unnest($1::int8[], $2::text[])`. "Not in" is `!= all($1)`; `!= any` is true for almost every row.
- **`fetch_all` then `.len()`, `.filter` or `.take`**: count, filter or limit in SQL.
- **A pool built inside a handler**: build it once, in the application state.
- **`fetch_all` in a job or an export**: `fetch`, which streams. A page with a limit stays as it is.
- **Blocking in `async fn`** (`std::fs`, `thread::sleep`, a sync client): `spawn_blocking` for work that ends; rayon or a bounded pool for heavy CPU. In a sync `fn` it is right.
- **`std::sync::Mutex`** is the right one when the guard does not cross an `.await`. The finding is the guard that does; swapping every mutex for Tokio's is not the fix.
- **Independent awaits in a row**: `try_join!`. Not on one connection or transaction.
- **An iterator is lazy**: a `map` that builds futures runs nothing until something polls it, so look for the `join_all`, `buffer_unordered` or `JoinSet` that consumes it.

Proof: statements at 2 and 20 items; `tokio-console` or a timer around the poll for blocking; `criterion` for allocation.

Lock: the clippy lint as `deny` in `Cargo.toml`; `disallowed-methods` in `clippy.toml` for the blocking call; a query-count test.
