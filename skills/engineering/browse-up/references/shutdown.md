# Shutting down

Run this only when the user asks. `S` stands for the `node .../scripts/dev-up.cjs` command exactly
as [`SKILL.md`](../SKILL.md) spells it, with the skill's base directory filled in.

1. `S owner PORT` and `S state PORT show`.
2. Stop the server.
   - `via=dev-up` → `S stop PORT`. It sends SIGINT to every process of the service
     `dev-up-PORT`, then SIGKILL after 10 s. On Windows it ends the process tree at once.
   - `via=other` → the server was running before this skill. Leave it up unless the user names
     it. Then `S stop PORT --force`. `STILL_BOUND` says whether SIGKILL went out: after it, a
     supervisor respawns the server (a `turbo dev` in a terminal, a process manager). Tell the
     user and leave it.
3. `TaskStop` the `watcher_task` when `watcher_alive=yes`. A run with no watcher skips this.
4. Close the tabs: `tabs` with `action: "close"`, `group: "LABEL"`, the label `group` prints. It
   closes `dev-PORT`, the tabs subagents and prototypes left in the group, and their popups. A
   `dev-PORT` from before the skill grouped tabs has no group: close it with `tab: "dev-PORT"`.
   Leave every other tab alone.
5. `S state PORT rm`. The log stays for later reading. The next `serve` rotates it.
6. `S gc`. It deletes the files of ports that are down and untouched for 7 days, and prints each
   one. The profile and each checkout's port stay.

## A state file from another session

`owner` says `state=other`. That session's watcher ended with it, so skip step 3. The tab id
`dev-PORT` and the label are the same for every session in this checkout, so steps 2, 4 and 5
work as written.
