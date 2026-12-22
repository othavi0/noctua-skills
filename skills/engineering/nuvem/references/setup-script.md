# The repo's cloud script

One command, versioned in the repo, that a session runs with no other instruction. In the first repo that has one, the setup takes 23 seconds, the build 102 and 570 browser tests 372.

## What it does, in order

1. **Refuses to run elsewhere**: exit unless `CLAUDE_CODE_REMOTE` is `true`. It creates `.env` files and recreates a database, which must never happen on a developer's machine.
2. **Toolchain** at the version the repo pins. The image ships its own Bun and Node; a pinned Bun comes from npm (`npm install --prefix <dir> bun@<version>`), put first in `PATH`.
3. **Dependencies** from the lockfile.
4. **Browsers**: the Chromium the project's own Playwright asks for, from `cdn.playwright.dev`, which has to be in the environment's allowed domains. The image's Chromium is another build.
5. **Services**: PostgreSQL 16 and Redis 7 come installed and stopped. Start them on every run, because they stop when the machine sleeps.
6. **`.env`** with values generated there, and only when it does not exist. Production secrets never go in.
7. **Migrations and synthetic data.** Seed what the tests take for granted: rows enough for a list to scroll, the lookup tables an import expects. Never a copy of real data.
8. **Build, then the tests**, with whatever arguments the caller passed.

## How it behaves

- Each step prints one line with its time and keeps its output in a log; a failed step prints the end of that log and exits with its code.
- Running it again in the same session reuses what is ready.
- It ends with a summary: passed, failed, flaky, not run, and the error of each failure. The session reports that, instead of reading a long log.
- A download blocked by the network exits with its own code and names the setting to change.

## Proof

Run it in a **new** session, in the repo's own environment, with a brief that forbids fixing anything by hand. Done when that session exits 0 from a bare machine. Then point the repo's docs at the command, so a session that never saw this skill finds it.
