---
name: browse-up
description: >-
  Starts this project's dev server on one port as a background service and opens a tab on it in
  the user's own browser through Browse (the `browse` MCP server), logged in as a test user. Use for
  `/browse-up [port]`, or when asked to start, restart, open or watch this project's dev server
  with Browse. Not for Claude in Chrome (dev-up) or headless testing (agent-browser).
# argument-hint, allowed-tools and hooks are Claude Code fields, not part of the Agent Skills spec.
# Drop them before uploading this folder to claude.ai or the Skills API.
argument-hint: "[port]"
allowed-tools:
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs owner *)
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs preflight *)
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs wait *)
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs logs *)
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs watch *)
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs state *)
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs port *)
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs port)
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs plan *)
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs plan)
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs profile)
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs group)
  - PowerShell(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs owner *)
  - PowerShell(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs preflight *)
  - PowerShell(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs wait *)
  - PowerShell(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs logs *)
  - PowerShell(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs watch *)
  - PowerShell(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs state *)
  - PowerShell(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs port *)
  - PowerShell(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs port)
  - PowerShell(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs plan *)
  - PowerShell(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs plan)
  - PowerShell(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs profile)
  - PowerShell(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs group)
hooks:
  UserPromptSubmit:
    - hooks:
        - type: command
          command: node -e "try{require(require('os').homedir()+'/.cache/browse-up/unwatched-hook.cjs')}catch(e){}"
---

# browse-up

One dev server on one **port**, and one **tab** on that port. The port is the key to both:

- The server is the background service `dev-up-PORT`: a systemd user unit on Linux, a supervisor
  process on Windows.
- The tab has the Browse id `dev-PORT`. Pass that id as `tab` to every `browse` call.
- The tab sits in this checkout's tab group, `LABEL`: the repo name, plus ` · WORKTREE` in a
  linked worktree. `plan` prints it. Every tab this run opens passes it as `group`, so each
  project gets its own group in the browser, and `list` and `close` by group touch only its tabs.
- The app URL is `http://PORT.localhost:PORT`. Use that URL in the tab and in every origin variable.
  Cookies ignore the port, so two apps on plain `localhost` overwrite each other's login. Each
  `PORT.localhost` host keeps its own cookies. `127.0.0.1` blocks Next's hot reload.

`PORT` below is the literal port number. A command such as `owner PORT` is the shell call
`node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs owner 3000`, the whole command in Bash and in
PowerShell alike. Type that whole path on every call, from the checkout this session works in. A
path held in a variable or inside `eval` misses `allowed-tools`, and a worktree session refuses it.

On Windows the script needs Node 20 or later and nothing else:

- The service is a supervisor process, not a systemd unit. It restarts a failed server the same
  way, but it has no memory cap: `--mem` and `--swap` do nothing, and `stop` ends the server's
  process tree at once instead of sending Ctrl-C first.
- Windows shows no other process's directory, so `owner` prints `cwd=?` and `mine=no` for a
  server this skill did not start. Treat it as foreign.
- The dev command runs in Git Bash when Git for Windows is installed. Without it, leading
  `NAME=value` words go to the environment and the rest runs in `cmd.exe`, so
  `BETTER_AUTH_URL=http://PORT.localhost:PORT next dev -p PORT` works in both.
- Without Git Bash, Claude Code runs commands in PowerShell. `allowed-tools` lists the PowerShell
  form too, but the first call may still ask for permission once. A skill path with a space needs
  quotes: `node "C:\Users\Ana Lima\.claude\skills\browse-up\scripts\dev-up.cjs" owner 3000`.

Two things outlive the run, so the next one starts from them:

- The **profile** holds what this repo needs: app directory, dev command, login. Every worktree of
  the repo reads the same file. `plan` prints it.
- Each checkout keeps its **port**. `plan` prints the one this checkout used last, so a worktree
  returns to the host that holds its login cookie.

## 0. Plan

Run `plan`, or `plan PORT` when an argument names the port. Where the `mcp__browse__*` tools
are already callable, there is nothing to load. Where `ToolSearch` exists and they are not, load
them in the same message with
`ToolSearch "select:mcp__browse__execute,mcp__browse__tabs,mcp__browse__status"`. No
`mcp__browse__*` tool to call →
[`references/troubleshooting.md`](references/troubleshooting.md). `plan` exits 0 and prints:

- `PORT n` → use `n` and say so in one line.
- `NO_PORT next=n` → use `n`: the first port nothing listens on, counting up from the profile's
  `port`. The profile's `port` is where a new checkout starts counting, so it stays as it is
  when this checkout lands on another one.
- `NO_PORT` alone → `plan <the port in the manifest's dev script>`. Ask only when the script
  names none.
- `GROUP label=LABEL` → keep `LABEL` for every `tabs` call.
- `OWNER ...` → step 1.
- `PROFILE file=F` → the lines below it replace steps 2.1 and 2.3 and the discovery in
  [`references/login.md`](references/login.md). Replace `PORT` in them with the port. Its `dev`
  line already carries the prefix that a `warn pinned port` asks for.
- `NO_PROFILE file=F` → discover as the steps say, then write `F` in step 4.

## Back in the middle of a run

After a compaction, a restart or long subagent work, check before you touch the tab:
`plan PORT`, `state PORT show`, and `tabs` with `action: "list"`, `group: "LABEL"`. Re-run only the
step of each dead piece. An app session can expire while the run sits idle, so read `page.url()`
before you take a screenshot.

## 1. Who holds the port

The `OWNER` line says `FREE`, or `BUSY pid=N cwd=DIR mine=... via=... state=...`:

- `FREE` → `state PORT init`, then step 2.
- `mine=yes state=mine` → this session already set it up. Go to "Back in the middle of a run".
- `mine=yes`, any other state → this checkout already serves it. `state PORT init`, skip step 2.
- `mine=worktree` → another checkout of this repo serves it, often for another session. Leave it
  alone, whatever `state=` says: `port PORT` names the next free port. Serve there and say so in
  one line. Take the port over with Restart only when the user asks for this checkout on it.
- `mine=orphan` → the server's directory was deleted. `stop PORT`, tell the user the pid and cwd
  it prints, then `state PORT init` and step 2.
- `mine=no` or `mine=?` → a foreign process. Leave it alone. Run `owner` on the next port up until
  one is `FREE`, serve there, and tell the user which process holds the port they asked for.

## 2. Start the server

1. Find the app directory, from the profile's `app_dir` when there is one. In a monorepo, that is the workspace whose `dev` script starts the app
   the user means. Ask with `AskUserQuestion` only when two or more fit.
2. `preflight <app dir>`. Run every `run` line. A `todo` line needs a decision.
   - `warn pinned port` → an auth or CORS origin in `.env` names a `localhost` URL. Prefix the
     dev command with each variable the line names, set to the app URL:
     `BETTER_AUTH_URL=http://PORT.localhost:PORT next dev -p PORT`. The prefix is for the host,
     so add it even when the line names the port you serve. Without it, sign-in answers 403
     `Invalid origin`.
     The log then says that OAuth is off or the issuer is not loopback → the app accepts OAuth
     only on plain `localhost`. Tell the user in one line. Username and password login still
     works.
   - A `run` or `todo` line about missing dependencies or `.env`, and a profile `prepare` line →
     run `prepare` from the checkout root in place of those lines.
   - `warn served` → this directory already runs a dev server on another port, and Next 16 allows
     one per folder. Use that port: `state PORT rm`, say the real port in one line, and return to
     step 1 with it.
3. Build the dev command, from the profile's `dev` line when there is one, else from the
   manifest's `dev` script. Pin the port with the framework's flag
   (`--port`, `-p`, plus `--strictPort` for Vite) or the `PORT` variable. When the script
   hardcodes a port, run the script's own command with the number swapped and its env prefix
   kept. Leave `package.json` as it is.
4. Launch with a foreground shell call:

   ```bash
   node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs serve PORT --dir <app dir> -- '<dev command>'
   ```

   `serve` returns `STARTED unit=dev-up-PORT log=FILE`. The service outlives this session's
   background-task limits, and on Linux it is capped at 8G of RAM. After you edit `.env` in this
   session, prefix the command with `set -a; . ./.env; set +a;` (bash, Git Bash on Windows).
5. `wait PORT`, as a foreground shell call with `timeout: 600000`. `READY` → step 3. Any other
   verdict prints the log tail: read it, then
   [`references/troubleshooting.md`](references/troubleshooting.md).

Every server this session starts goes through `serve` and stops through `stop PORT`, a prototype
on another port included. A `pkill -f` by name kills this shell too.

## 3. Open the tab

`OPEN` is the app URL. With a profile `login` line, first run `login` as
[`references/login.md`](references/login.md) says, and `OPEN` is the `open=` URL it prints.

1. `tabs` with `action: "new"`, `id: "dev-PORT"`, `url: OPEN`,
   `group: "LABEL"`, `keepOpen: true`. The call is safe to repeat: an existing `dev-PORT` comes
   back as it is, with `existed: true` and no navigation.
   - `existed: true` with no `group` or another one → the tab predates this label, and a tab keeps
     its first group. `tabs` `action: "close"`, `tab: "dev-PORT"`, then this step again.
   - `existed: true` → in the smoke below, replace `page.reload()` with
     `await page.goto(OPEN, { timeout: 60000 })`.
   - The call says that no browser is connected → `status`, pass its `nextStep` to the user, wait.
2. Smoke, one `execute` on `tab: "dev-PORT"`:

   ```js
   await pageConsole.start();
   await page.reload();
   const errors = (await pageConsole.read({ errorsOnly: true })).entries.map((e) => e.text);
   await pageConsole.stop();
   const user = await page.evaluate(async () => {
     const r = await fetch("/api/auth/get-session");
     return r.ok ? (await r.json())?.user?.username ?? null : null;
   });
   return { url: page.url(), title: await page.title(), errors, user };
   ```

   Take the fetch path and the field from the profile's `session` line. Without one, leave
   `user` out.

3. The `url` ended on a login route (`/login`, `/auth`, `/sign-in`, `/entrar`, `/acesso`) →
   [`references/login.md`](references/login.md). Log in before you report anything about the page.
   Any other `url` → report `user`, or the user name the page shows.

## 4. Hand back

1. With `NO_PROFILE` in step 0, write the profile to the file it named, now that the run proved
   each line. Paths are relative to the checkout root, and `PORT` stands for the port:

   ```
   app_dir: apps/web
   port: 3001
   dev: BETTER_AUTH_URL=http://PORT.localhost:PORT next dev --port PORT
   prepare: bun run setup:worktree
   login: /api/auth/sign-in/username -- jq -c --arg u teste-admin '{username:$u, password:.[$u]}' .usuarios-teste.json
   session: GET /api/auth/get-session → user.username
   notes: OAuth is off on PORT.localhost.
   ```

   `login` is the path and the body command of the `login` call, default user included.
   `prepare` is the repo's own setup of a fresh worktree, when it has one. The profile names
   where a password lives and never holds one. A profile line that a run
   proves wrong → fix that line in the same run.
2. Report the port, the app URL, the log path from `serve`, the tab id `dev-PORT`, the logged-in
   user, and the smoke result: clean, or the errors it found. Called as a proof step inside other
   work, the handback is one line in that task's report.

## Errors in the server log

The skill's hook prints new errors from the server log on the user's next prompt, and says when
the server is down. That covers a normal run with no watcher. Read `logs PORT` yourself after an
action in the tab fails.

Arm a watcher only when the user asks to watch the log, or tests in the tab by hand while you
wait. Load `Monitor` and `TaskStop` with `ToolSearch "select:Monitor,TaskStop"`, then arm one
Monitor: command `node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs watch PORT`, description
`errors on port PORT`, `timeout_ms: 1800000`. Then `state PORT set watcher_task=<id from the
Monitor's return>`.

- A real error → report it. A one-off blip (DNS, one failed external call, a deprecation
  warning) → ignore it.
- A line that keeps coming and changes nothing the user sees → `state PORT exclude '<literal text
  from the line>'`. With a watcher armed, `TaskStop` it and arm it again.
- The Monitor expires after 30 minutes. Let it lapse. That wake-up turn repeats the action that
  waits on the user, or the last result the user has not seen, and nothing about the watcher.
- Before you or a subagent edits served code, installs dependencies or runs a migration:
  `state PORT pause`, and `TaskStop` an armed watcher. `state PORT resume` when typecheck or
  tests are green.

## In the tab

The `browse` server's own instructions cover inspect, act, verify. These rules are what past runs
got wrong:

- Pass `tab` to every `execute`. Without it, `page.goto` opens a nameless tab outside the group,
  and nothing closes it. Any other page this run needs, a prototype on another port included,
  gets its own `tabs` `new` with an id (`dev-3013`) and `group: "LABEL"`, and `serve` for its
  server: Browse refuses `file:` URLs.
- An `execute` that failed partway through a submit may have sent it. Read `page.url()` or a
  `snapshot()` before you repeat it, never blind.
- Return compact objects (a URL, a status, a few fields), never a page dump.
- Put dependent steps in one `execute`, and wait on a condition between them: `page.waitForURL`,
  `page.waitForSelector`, `page.waitForLoadState`. A fixed sleep after a submit acts on the old
  page.
- Click through `ref("e12")` from `snapshot()`, or `page.getByRole`. `snapshot()` stops at 80
  items: pass `{ find: "text" }` or `{ within: "selector" }` for the rest.
- Check a layout by measuring it, in one `execute`:

  ```js
  await browse.emulate({ viewport: { width: 390, height: 844 } });
  await page.goto("http://PORT.localhost:PORT/<route>", { timeout: 60000 });
  const overflow = await page.evaluate(() => {
    const w = document.documentElement.clientWidth;
    const out = (r) => r.right > w + 1 || r.left < -1;
    return [...document.querySelectorAll("body *")]
      .filter((e) => out(e.getBoundingClientRect()))
      .slice(0, 10)
      .map((e) => e.tagName + "." + e.className);
  });
  const shot = overflow.length ? await page.screenshot({ fullPage: true }) : null;
  await browse.emulate({ viewport: "reset" });
  await page.reload();
  return { overflow, shot };
  ```

  Take the screenshot without overflow too when the user asked to see the page. The reset takes
  effect on the reload. A full-page capture draws `position: fixed` bars in the
  middle of the image and leaves content that fades in on scroll faint: judge the layout by the
  measurement. A child of a container that scrolls sideways on purpose is not overflow. One viewport screenshot has passed a
  broken layout before.
- The hook and the watcher see the server log only. Client errors stay in the browser: run the
  smoke script again when a screen looks broken or an action fails.
- The first visit to a route compiles it. Give that `page.goto` a `timeout` of 60000.
- A subagent that drives the app opens its own tab, `dev-PORT-<name>`, with `group: "LABEL"`,
  and closes it. It never stops or restarts the server. Give it `LABEL` and the port in its brief.
- A `handoff` holds its tab until the user finishes. Another `execute` on that tab waits up to 90
  s and fails: wait for the handoff, or work in another tab.
- `tabs` or `execute` says that no tab has the id `dev-PORT` → the user closed it, or dismissed
  the browser's debugging bar, which releases every agent tab of every project at once. Run step 3
  again: the app's session may have expired while the tab was gone.

## Restart

For new code, a new `.env`, or another worktree on the same port. Keep the port: the login cookie
belongs to `PORT.localhost`.

1. `owner PORT`. `via=dev-up` or `mine=orphan` → `stop PORT`. `via=other` → leave it running,
   serve on the next `FREE` port and tell the user the real port.
2. `state PORT init` from the directory you will serve. For another worktree, `preflight` there.
3. Launch and wait as in steps 2.4 and 2.5.
4. Reload the tab: `await page.goto("http://PORT.localhost:PORT")` on `tab: "dev-PORT"`, then
   step 3.3 when the URL ends on a login route.

## Shutting down

Server and tab stay up until the user asks for a shutdown. Then follow
[`references/shutdown.md`](references/shutdown.md).
