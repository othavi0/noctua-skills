# Project notes for Managed Agents

Each repo gets two notes in `~/.config/nuvem/projects/`, named after the repo folder:

- `<repo>.md` goes to the container, prepended to every brief for that repo: the **recipe** that gets the repo running there.
- `<repo>-local.md` stays here: how to apply the patch and deliver it in this repo.

They live outside the skill, so an update never erases them. Add a line every time a patch fails here for a reason the container could not see, and cut the lines the repo has outgrown before each batch: a note that names a version or a command is stale once the repo changes it.

## `<repo>.md`

Point at the repo's own docs where they say it, and write only what they leave out:

1. The toolchain at the pinned version, and how to install it in an Ubuntu 24.04 container.
2. The install command.
3. Services: PostgreSQL 16 and Redis 7 come installed and stopped. How to start them and create the database.
4. Env: every variable the app or the tests read, with throwaway values. Production secrets never go in.
5. Data: migrations, seeds, test factories.
6. The checks to run, with their expected output. Browser tests go to a Claude Code cloud session.

Then **What the local pipeline checks that the container cannot see**: tests that pass there only because the container has something the local run lacks, absolute URLs or ports baked into env, budgets measured against a main that moves, and conventions a linter or a reviewer enforces.

## `<repo>-local.md`

- How a worktree is created and prepared, and what must exist before `git am`.
- The cheap checks to run after applying, with memory caps if the machine needs them.
- How delivery works, by a pointer to the repo's docs.
