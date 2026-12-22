# Fix

Changes code: one class per PR, with its lock.

1. **Start from the last report.** Read the file `$S status` names and run `$S report`. Leave `$S inventory` alone: it opens a new ledger and puts this one away. With no report, or when what the user named is not in it, run the playbook that fits, narrowed to that, and come back.
2. **Choose the class.** The user's words name it. Otherwise ask once, describing each by what the person sees, the one with the most gain for the least risk first. An `owner` item is fixed only when the user picked it.
3. **Measure again.** Read the reference of the class and `references/locks.md`. Open every place and repeat its "before" today. One that no longer costs anything is `dropped`.
4. **Fix every place** and delete the old way, with the helper, docs and examples that taught it. Measure again with the same command. A place that did not improve goes back to how it was, and the PR says so. Tests near each place prove the behaviour is the same.
5. **Lock it.** Done when the lock fails on a real past error of this repo, passes on the fixed tree, runs where the other checks run, and ships in the same PR.
6. **Settle.** `$S close ID,ID fixed "before -> after, where"`, with `keys N/N` for a rewritten query. The next `$S status` shows what is left.

Follow the repo's own branch, commit and PR rules. Then tell the user what is left in the report.
