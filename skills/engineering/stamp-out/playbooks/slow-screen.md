# Slow screen or database

Covers one screen, list, search, report or job, from the entry point down to the queries. References: the language's and `postgres.md`.

1. Find the entry point. People name a screen by what they read on it, so search for its title or address. With no screen named, take the five entry points that run the most queries.
2. Follow it down to every query, and write down the files and the tables on the way.
3. Run `$S code`, and `$S db` with `DATABASE_URL` on a **local** database whose schema matches the checkout, passed the way the repo passes secrets. Then `$S batch --path 'REGEX'`, with those files and `db:TABLE` for each table.
4. When the application runs locally, open the screen with a short and a long list and count with `$S live`. Otherwise count by reading: the same read twice in a request does not show up in the script.
5. A cause that lives in a shared helper has other places in the same group. They stay in the report: that is the spread.

Done when every query of the screen has a time and a count, or a line saying what is missing. When none of them explains the wait, say where the time goes.
