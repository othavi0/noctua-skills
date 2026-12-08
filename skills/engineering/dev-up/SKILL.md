---
name: dev-up
description: >-
  Starts this project's dev server on one port as a systemd user unit, pins a Claude in Chrome tab
  you own on it, and logs in a test user, without touching other servers or tabs. Use for
  `/dev-up [port]`, or when asked to start, run, serve, restart, open or watch this project's dev
  server on a port in the user's own browser. Asked for
  headless, or run by an agent that tests with agent-browser, it starts the server and no tab.
# argument-hint, allowed-tools and hooks are Claude Code fields, not part of the Agent Skills spec.
# Drop them before uploading this folder to claude.ai or the Skills API.
argument-hint: "[port]"
allowed-tools:
  - Bash(bash ${CLAUDE_SKILL_DIR}/scripts/dev-up.sh plan*)
  - Bash(bash ${CLAUDE_SKILL_DIR}/scripts/dev-up.sh owner *)
  - Bash(bash ${CLAUDE_SKILL_DIR}/scripts/dev-up.sh preflight *)
  - Bash(bash ${CLAUDE_SKILL_DIR}/scripts/dev-up.sh wait *)
  - Bash(bash ${CLAUDE_SKILL_DIR}/scripts/dev-up.sh logs *)
  - Bash(bash ${CLAUDE_SKILL_DIR}/scripts/dev-up.sh watch *)
  - Bash(bash ${CLAUDE_SKILL_DIR}/scripts/dev-up.sh state *)
hooks:
  UserPromptSubmit:
    - hooks:
        - type: command
          command: 'p="$HOME/.cache/dev-up/dev-up.sh"; [ -f "$p" ] && bash "$p" unwatched; true'
---

# dev-up

One dev server on one **port**, one browser **tab** you own at that port, one **log** the
skill's hook reads for errors. The port is the key: the server binds it, the tab points at it, and every file in
`~/.cache/dev-up/` is named after it.

`scripts/dev-up.sh` does the mechanical part. A command below such as `owner PORT` is the Bash call
`bash ${CLAUDE_SKILL_DIR}/scripts/dev-up.sh owner 3000`: type the whole path at the start of every
call, so `allowed-tools` matches, and never assign it to a shell variable. Every command prints its
verdict on the first line (`FREE`, `READY`, `DIED`, ...). Write the state only through its `state`
command.

`PORT` below is the literal port number.

## Invocation

- `/dev-up PORT`: steps 0, 1, 2, 4 and 5.
- The request says headless or agent-browser, or you are an agent testing with no user at the tab:
  steps 0, 1 and 2, then [Headless](#headless). No tab.
- The argument is a URL: open a tab on it (steps 4.1 to 4.2.4 with that URL). No server or state.
- No argument: step 0 picks the port. No `dev` script in the folder → say there is nothing to run.
- Called in the middle of other work, to check that work, with no request to see the result: run
  the steps, then shut down what this run started as [Shutting down](#shutting-down) says. The
  handback becomes one line in that task's report.

## Gotchas

- Every server goes through `serve`, a static folder or a prototype too:
  `serve PORT -- 'python3 -m http.server PORT'`. A background process ended with `pkill -f` takes
  other sessions' servers down with it.
- `S="bash ..."; $S owner 3000`, or the path inside an `eval` string, misses `allowed-tools`, and a
  session isolated in a worktree refuses it as "a command whose name is computed at runtime".
  Paste the whole path on every call.
- In a session isolated in a worktree, run the script from that worktree. A `cd` to the main
  checkout is refused with "Run the plain command from <worktree>".
- Cookies ignore the port: every server on `localhost` shares one cookie jar. Two apps that use
  the same cookie name, such as two worktrees of one repo each with its own database, overwrite
  each other's login, so a login on one port logs the other out or shows the other port's user
  for a minute. The app URL is therefore `http://PORT.localhost:PORT`: Chrome resolves every
  `*.localhost` name to this machine and keeps a separate cookie jar per host.
- Serving a port other than the one a `warn pinned port` line names breaks login: Better Auth
  trusts only the origin in `BETTER_AUTH_URL`, and sign-in on the new port answers 403
  `Invalid origin`. Prefix the dev command with every variable the `warn` lines name, pointed at
  the app URL: `BETTER_AUTH_URL=http://PORT.localhost:PORT next dev -p PORT`.

## 0. Plan

`plan`, or `plan PORT` when the user named the port, prints in one call what the run starts from.
`NO_PORT` and `NO_PROFILE` mean a repo this skill has not seen yet. The profile, one file per repo in
`~/.cache/dev-up/profiles/`, is shared by its worktrees and clones.

- `PORT n` → use `n`; say it in one line when the user named none. `NO_PORT next=n` → use `n`.
  `NO_PORT` → the port the manifest's `dev` script names, else ask. `OWNER` is step 1's answer.
- `PROFILE file=F` → its lines, with `PORT` filled in, replace the discovery in steps 2 and 4.2.3;
  read no app code for them. `NO_PROFILE file=F` → discover, then write `F` in step 5.

## 1. Who holds the port

`owner PORT`, or step 0's `OWNER` line, prints `FREE`, or `BUSY pid=N cwd=DIR mine=... via=... state=...`:

- `FREE` → `state PORT init`, from any folder of the checkout you will serve, then step 2.
- `mine=yes state=mine` → this session already set it up. `state PORT show` says which piece is
  dead: re-run only that step (4 for the tab).
- `mine=yes`, any other state → this checkout serves it. `state PORT init`, skip step 2. With
  `via=other` the server writes no log here, and the hook only reports it going down.
- `mine=worktree`, whatever `state=` says → another worktree of this repo serves other code. Leave it up, with no question:
  run step 1 again on the next port up until `owner` prints `FREE`, serve this checkout there, and
  tell the user the real port in one line.
- `mine=orphan` → the server's working directory was deleted, so it serves a removed worktree.
  `stop PORT` without asking; it prints `STOPPED orphan pid=N cwd=DIR`. Tell the user that PID and
  cwd in one line, then `state PORT init` and step 2.
- `mine=no` or `mine=?` → a foreign process. Leave it as it is, with no question: run step 1 again
  on the next port up until `owner` prints `FREE`, serve this checkout there, and tell the user in
  one line which process (pid, cwd) holds the port they asked for.

## 2. Start the server

1. `preflight`, with no port, in the app's directory. Run every `run` line it prints, or the
   profile's `prepare` line instead when they are about dependencies or `.env`; a `todo` line needs
   a decision. A `warn pinned port` line means an auth callback or CORS origin is pinned to an
   address. Even when it names this same port, the host differs (`PORT.localhost`, not
   `localhost`): keep the user's port and prefix the dev command as in [Gotchas](#gotchas). A `warn
   served` line means this directory already runs a dev server on another port, and Next 16 starts
   one `next dev` per folder: use the server that runs, with no question. `state PORT rm`, say the
   real port in one line, and go back to step 1 with it.
2. Take the app directory and dev command from the profile's `app_dir` and `dev`, else find the
   dev command in the manifest. In a monorepo (`workspaces`, `turbo.json`, `pnpm-workspace.yaml`,
   `nx.json`) the root `dev` starts every app: list the workspaces with a `dev` script, ask with
   `AskUserQuestion` when there is more than one, and launch from that app's directory.
3. Pin the port with the framework's flag (`--port`, `-p`; add Vite's `--strictPort`) or the app's
   `PORT` env var. When the `dev` script already hardcodes a port, run the script's command itself
   with the number swapped and the env prefix kept: `TZ=UTC next dev -p 3001` becomes
   `TZ=UTC next dev -p PORT`. `serve` puts the local `node_modules/.bin` and `.venv/bin` first on
   `PATH`, so the bare binary name resolves. Leave `package.json` as is.
4. Launch with a foreground Bash call, not `run_in_background`:

   ```bash
   bash ${CLAUDE_SKILL_DIR}/scripts/dev-up.sh serve PORT --dir <app dir> -- '<dev command>'
   ```

   `serve` starts the command as the systemd user unit `dev-up-PORT` with this shell's
   environment and returns `STARTED unit=dev-up-PORT log=FILE`. Claude Code's background-task
   time limit and memory cleanup do not reach a unit. The unit is capped at 8G of RAM and 1G of
   swap. `--mem SIZE` and `--swap SIZE` change the caps; `--mem none` lifts both, only when the
   user asks.
   After editing `.env` this session, prefix the command with `set -a; . ./.env; set +a;`.
5. Wait with a foreground Bash call and `timeout: 600000`: `wait PORT`. `READY` → the next step of your invocation. Any other
   verdict (`DIED`, `HTTP_5XX`, `BUSY_OTHER`, `BOUND_NO_HTTP`, `TIMEOUT`) comes with the log tail:
   read it, then [`references/troubleshooting.md`](references/troubleshooting.md).

## 3. Server errors

On the user's next prompt the skill's hook prints the error lines the log got since the last one,
and says when the server is down. That covers a normal run, so arm no watcher. Read `logs PORT`
yourself when an action in the tab fails.

Arm a watcher only when the user asks to watch the log, or tests in the tab by hand while you
wait. Load `Monitor` and `TaskStop` with `ToolSearch "select:Monitor,TaskStop"` and arm one
Monitor: command `bash ${CLAUDE_SKILL_DIR}/scripts/dev-up.sh watch PORT`, description
`errors on port PORT`, `timeout_ms: 1800000` (the tool's ceiling). Its return reads `Monitor started
(task <id>, ...)`: run `state PORT set watcher_task=<id>`.

- Expiry → let it lapse. The expiry still wakes a turn, and that reply never mentions the watcher:
  it repeats the action that waits on the user, or the last result the user has not seen.
- A real error → report it. A transient blip (DNS `EAI_AGAIN`, one failed external call, a
  `DeprecationWarning`) → ignore it.
- A recurring line that changes nothing the user sees → `state PORT exclude '<literal text from the
  line>'`; with a watcher armed, `TaskStop` it and arm it again. Keep HMR errors (`ReferenceError`,
  `Module not found`) out of the excludes: after an edit they are real bugs.
- Before you or a subagent edits code this server serves, installs deps, or runs a migration:
  `state PORT pause`, which keeps the hook quiet, and `TaskStop` an armed watcher. `state PORT
  resume` when that round ends (typecheck or tests green).

## 4. Pin the tab

Load the browser tools in one call:

```
ToolSearch "select:mcp__claude-in-chrome__list_connected_browsers,mcp__claude-in-chrome__select_browser,mcp__claude-in-chrome__tabs_context_mcp,mcp__claude-in-chrome__tabs_create_mcp,mcp__claude-in-chrome__navigate,mcp__claude-in-chrome__read_console_messages,mcp__claude-in-chrome__read_network_requests,mcp__claude-in-chrome__browser_batch,mcp__claude-in-chrome__javascript_tool,mcp__claude-in-chrome__tabs_close_mcp"
```

No `mcp__claude-in-chrome__*` tool comes back → [`references/setup.md`](references/setup.md).

1. Browser. `list_connected_browsers`, then keep only devices on this machine, since `localhost`
   resolves only here: `onThisComputer: true` when the field is present, else `isLocal: true`.
   - None local → ask the user once to open this machine's browser and click Connect in the
     extension, then wait for the answer: no second `list_connected_browsers`, no `pgrep`, no
     other browser tool. The call errors → [`references/setup.md`](references/setup.md).
   - One local → use it.
   - Several local → read `${XDG_CONFIG_HOME:-$HOME/.config}/dev-up/browser` before any question.
     It holds `deviceId=` and `name=` lines. Either one can change between sessions, so a device
     matching either line is the hit: `select_browser` with its current deviceId, or go straight
     on when it is already `inUse`. A hit answers the question the list output tells you to ask.
     Miss → `AskUserQuestion` with the local devices, then write both lines for the pick. Copy the
     `deviceId` from a fresh `list_connected_browsers`, since `switch_browser` returns none.
2. Tab. Every call here waits for the previous one to return, on the same tab:
   1. `tabs_context_mcp` with `createIfEmpty: true`. Reuse a tab already at `PORT.localhost:PORT`, or
      the empty `chrome://newtab` tab that call just created, else
      `tabs_create_mcp`.
   2. One `browser_batch`: `navigate` to `http://PORT.localhost:PORT`, `read_console_messages`,
      `read_network_requests`, `navigate` to the root again, the title call below,
      `tabs_context_mcp`. The first
      `navigate` takes a new tab off `chrome://newtab`, where the reads fail. The two reads start
      the recording before the second `navigate` reloads the page, so never report them as a
      smoke result. The last call gives the real URL, after any login redirect.
   3. The URL ended on a login route (`/login`, `/auth`, `/sign-in`, `/entrar`, `/acesso`,
      `/conta`) → log in, by whose account it is.
      - A seeded test user of this local app, when the request names one or the repo documents a
        test login: you log in, with `login`. Never ask the user for a test password and never
        type or paste one into the tab: a value a tool fills is a parameter, and it reaches the
        transcript.

        ```bash
        bash ${CLAUDE_SKILL_DIR}/scripts/dev-up.sh login PORT <sign-in path> -- "<command that prints the request body>"
        ```

        Path and command come from the profile's `login` line, `USER` set to a user from `users`.
        Without one, the path is where the app's login form posts (Better Auth:
        `/api/auth/sign-in/username` or `/sign-in/email`), and the command prints the body from the
        repo's test-user file as in step 5's example, run from the folder that file is relative to. `LOGIN http=N cookies=N open=URL` → `navigate` the tab
        to that URL within 60 s, with the title call; later than that, run `login` again. The URL is on another port of the same host: a
        one-shot responder that sets the session cookies and redirects to the app. Confirm the
        user from the app's session endpoint (the profile's `session`; Better Auth: `/api/auth/get-session`) or the name the page
        shows, and report that name. Read only the user name out of that endpoint: the rest of its
        answer is the session token.
        - `LOGIN_FAILED http=401` → wrong user or wrong body. Fix it once; apps lock a user after
          a few failures.
        - `LOGIN_FAILED http=403` → the origin variable names another port: [Gotchas](#gotchas).
        - `LOGIN_FAILED http=5xx` → `logs PORT`. The database is usually down, which `wait` does
          not see.
        - `NO_COOKIE`, or the app has no sign-in endpoint → ask the user to log in.
      - Any other account (a real one, 2FA, OAuth) → stop and ask the user to log in. Continue
        when they confirm, then navigate to the route you need.
   4. Smoke, one `browser_batch`: `navigate` to the root with the title call, so the reads have a
      page load to show, then `read_console_messages` (`onlyErrors: true`,
      `pattern: "error|failed|exception"`), `read_network_requests` (`urlPattern: "/api"` or the
      app's data origin), and `javascript_tool` with `document.visibilityState`.
   5. `state PORT set tab_id=<id>`. This is `TARGET_TAB_ID`, the only tab you act on, and it stays
      on `PORT.localhost:PORT`. Another server or a prototype gets a new tab, created before you close
      an older one. Leave tabs on other ports or hosts and the tab group itself alone. When
      `tabs_context_mcp` stops listing `TARGET_TAB_ID`, the group was recreated: open a tab at the
      root and set `tab_id` again.

Confirm a URL with `tabs_context_mcp`, never with a screenshot.

### Port in the tab title

No tool renames the tab group, so the tab title carries the port. Follow every `navigate` on
`TARGET_TAB_ID` with this `javascript_tool` call in the same `browser_batch`, with `PORT` filled in:

```js
(() => {
  const p = '[PORT] ';
  const fix = () => { if (!document.title.startsWith(p)) document.title = p + document.title.replace(/^\[\d+\] /, ''); };
  window.__devUpTitle?.disconnect();
  window.__devUpTitle = new MutationObserver(fix);
  window.__devUpTitle.observe(document.head ?? document.documentElement, {childList: true, subtree: true, characterData: true});
  fix();
  return document.title;
})()
```

The observer puts the prefix back when the app sets its own title on a route change. A full
reload, from HMR or the browser, drops it until the next `navigate`.

## 5. Hand back

With `NO_PROFILE` in step 0, write `F` once the run proved each line, paths from the checkout root,
`PORT` for the port, no password; add `prepare: CMD` when the repo has a command that sets up a
new worktree. A line a run proves wrong → fix it in the same run.

```
app_dir: apps/web
port: 3001
dev: BETTER_AUTH_URL=http://PORT.localhost:PORT next dev --port PORT
login: /api/auth/sign-in/username -- jq -c --arg u USER '{username:$u, password:.[$u]}' .usuarios-teste.json
session: /api/auth/get-session → user.name
users: .usuarios-teste.json, an object {user: password}; default user teste-admin
```

`state PORT show` lists the tab id and whether the server is alive. Report the port, the log path,
the logged-in user, the tab id, and the smoke result: clean, the boot errors it
found, or `hidden`, which means screenshots and clicks stall until the user brings the tab forward.

## Restart

For new code, a new `.env`, or another worktree on the same port. Keep the port: the app URL
`PORT.localhost:PORT` holds the login cookie, so a new port logs the user out.

1. `owner PORT`. With `via=dev-up` or `mine=orphan`, `stop PORT`. With `via=other`, leave it
   running: serve on the next port `owner` calls `FREE` and tell the user the real port. When that
   listener runs from this same directory, use it instead, as in step 2.1.
2. `state PORT init` from the directory you will serve.
3. Another worktree → `preflight` there first.
4. Launch and wait as in step 2.4 and 2.5, with `--dir` pointing at the code to serve. `wait`
   answers `READY` only when the listener runs inside the unit `dev-up-PORT`.
5. Re-arm a watcher only when one was armed and `state PORT show` says it is dead. Navigate the
   tab to the root
   again, with the title call.

## After setup

- Driving or debugging the app through the tab → [`references/interacting.md`](references/interacting.md).
- Startup trouble, lost login, a server killed without an error →
  [`references/troubleshooting.md`](references/troubleshooting.md).
- Back after a compaction, a restart or long subagent work → `owner PORT` and `state PORT show`,
  then re-run the step of each dead piece.

## Headless

For an agent that tests with `agent-browser`, after steps 1 and 2:

- The app is at `http://PORT.localhost:PORT`. Every `agent-browser` call carries
  `--session devup-PORT`: each Bash call is a new shell, and a call without the name lands in the
  shared `default` session.
- Log in with the project's own test-login command when it has one. Else `login` as in step 4.2.3,
  and open its URL with `agent-browser --session devup-PORT open URL`.
- A session isolated in a worktree refuses a command with the word `eval` in it. Read the page
  with `snapshot`, `get` and `find`, or use the project's wrapper for scripts when it has one.
- When the test ends, shut down what you started, with no request:
  `agent-browser --session devup-PORT close`, `stop PORT`, `state PORT rm`. That is the whole
  shutdown here.

## Shutting down

A server and a tab the user asked for stay up until the user asks for a shutdown. What a run
started only to check its own work (a proof step, a headless test, a prototype) comes down when the
check ends, and the handback says so. With a tab, follow
[`references/shutdown.md`](references/shutdown.md).
