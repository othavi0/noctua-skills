# Python

Run `ruff check --select ASYNC` and add its hits. Count queries with `assertNumQueries`, `$S live` or the engine's `echo`, at 2 and 20 items.

## Queries

- **A relation read in a loop loads one row at a time**, also in a template, a property or a serializer method, where no loop shows. SQLAlchemy: `selectinload` for a collection, `joinedload` for many-to-one; `joinedload` of a collection needs `.unique()`. Django: `select_related` for one, `prefetch_related` for many. Reading only the key (`entry.blog_id`) costs nothing.
- **`len(qs)`, `if qs`**: `count()` and `exists()`, but only when the rows are not used afterwards. If they are, evaluate once; the extra call is an extra query.
- **`save()` in a loop**: `bulk_create`, `bulk_update` or `update()`. They skip `save()` and the signals, so a model that relies on either keeps the loop.
- **A connection per request**: Django's `CONN_MAX_AGE` is 0 by default, and an engine created inside a handler has no pool to reuse. Time a trivial request both ways. Behind pgbouncer in transaction mode, leave it at 0.
- **A large queryset in a job or an export**: `.iterator()`, so the rows do not all sit in memory.
- **Function on the column** (`__date`, `__iexact`, `func.lower`): see `postgres.md`.

## Async

- **A blocking call in `async def`** stops every request of that worker. In FastAPI, a route that only blocks becomes `def`, which runs in the threadpool. A helper you call yourself does not: use `asyncio.to_thread` or an async client. Proof: `PYTHONASYNCIODEBUG=1` logs callbacks over 100 ms.
- **Independent awaits in a row**: `asyncio.gather` or a `TaskGroup`, but never two on the same SQLAlchemy `AsyncSession`.
- **`@lru_cache` on a read** has no expiry and lives as long as the process. On a pure function it is right.

## Lock

SQLAlchemy `lazy="raise"`; Django 6.1 `fetch_mode(models.FETCH_RAISE)`; `assertNumQueries` on the view; ruff `ASYNC` in CI.
