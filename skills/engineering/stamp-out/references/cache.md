# cache

A cache is a promise about how old an answer may be. It enters only with two things written down: the **delay** somebody accepted and the **event** that invalidates it.

## Signals

- `same-read-on-many-routes`: one read called from many entry files.
- `cache-without-invalidation`: a cached value with no tag, expiry or invalidation near it.
- The script cannot see one request that asks the same thing several times. Call the loaders of the two or three hottest pages once each with the driver's logger on, and group the statements by text.

## Proof

- Time the read, and count how often it runs per request and per minute. Frequency times duration is the cost.
- Fix the query first and measure again. A read that became fast needs no cache.
- For a cache with no invalidation, reproduce the stale answer: write, read, and show the old value.

## Fix

- Same read twice in one request: request-scoped memoisation (React `cache`, a per-request loader). It has no staleness, so it needs no agreement.
- Across requests: a tag per entity, invalidated by the action that writes it, plus an expiry as the safety net. Ask the user for the accepted delay; without one the finding stays unproven.

## Leave alone

- Permissions, sessions, prices, stock, balances, and anything read right after its own write.
- Data that depends on who is asking, unless the key carries the person and the permission.
- A read that is already fast. Reading one row by primary key is not a finding, however many routes do it.

## Lock

One module owns the cache keys and tags, and a lint rule bans the raw cache API elsewhere. A test per cached read: write, then read the new value.
