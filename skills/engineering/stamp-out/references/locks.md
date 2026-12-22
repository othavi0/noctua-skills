# Locks

A lock makes the class impossible or loud. Take the highest rung that fits.

1. **Architecture**: the wrong way cannot be reached. It was deleted, is not exported, or sits behind a module boundary.
2. **Type**: the wrong call does not compile. A required argument, a branded type, a function that only takes the list.
3. **Lint**: a rule in the linter the repo already runs. A restricted import first, then a custom rule, then an ast-grep rule.
4. **Test**: asserts the effect. Number of queries, the plan, the value after a failed action.

**Ratchet**, when old cases stay: a versioned file with the count per file. The check fails when a count rises, and asks for the file to be updated when it falls. Use the ratchet script the repo already has.

## Prove the lock

1. Find a real past error: the file as it was before your fix, or an older commit that added a case (`git log -S'<pattern>' --oneline`).
2. Put that version in a scratch worktree (`git show REV:path`) and run the lock. It has to fail, on the right line.
3. Run it on the fixed tree. It has to pass.
4. Run it over the whole repo and read every hit. A lock that flags legitimate code gets switched off, so narrow it or name the exceptions, each with its reason and the condition that ends it.

The message says what to do instead, with the name of the right function. Wire it where the other checks run, and keep the rule in one place: the check, with at most one line in the agent rules pointing to the right way.

A lock that no past error can trigger is unproven: say so in the PR, or pick another rung.
