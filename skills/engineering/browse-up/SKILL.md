---
name: browse-up
description: >-
  Starts this project's dev server on one port as a background service and opens a tab on it in
  the user's own browser through Browse (the `browse` MCP server), logged in as a test user. Use for
  `/browse-up [port]`, or when asked to start, restart, open or watch this project's dev server
  with Browse. Not for headless testing.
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
  - Bash(node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs reclaim)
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

On Windows, read [`references/windows.md`](references/windows.md) before the first command.

Two things outlive the run, so the next one starts from them:

- The **profile** holds what this repo needs: app directory, dev command, login. Every worktree of
  the repo reads the same file. `plan` prints it.
- Each checkout keeps its **port**. `plan` prints the one this checkout used last, so a worktree
  returns to the host that holds its login cookie.

## Start with `up`

Run `up`, or `up PORT` when an argument names the port, as a foreground shell call with
`timeout: 600000`. Add `--no-login` when the request names another test user than the profile's
default, or none. Where the `mcp__browse__*` tools are already callable, there is nothing to load.
Where `ToolSearch` exists and they are not, load them in the same message with
`ToolSearch "select:mcp__browse__execute,mcp__browse__tabs,mcp__browse__status"`. No
`mcp__browse__*` tool to call →
[`references/troubleshooting.md`](references/troubleshooting.md).

`up` picks the port, checks who holds it, starts the server, waits for it and logs in, all from the
repo's profile. Read its last line. Steps 0 to 2 are in [`references/by-hand.md`](references/by-hand.md):

- `UP tab=dev-PORT url=URL` → step 3, with the `LABEL` of its `GROUP` line. `OPEN` is the `open=` URL
  of its `LOGIN` line, good for 60 s. With no `LOGIN` line, step 3 says how to log in.
- `PREPARE CMD` → run `CMD` from the checkout root, then `up` again.
- `run ...`, `todo ...` or `warn served ...` → step 2.2 for each such line, then `up` again. A `todo`
  that stays → steps 2.3 to 2.5.
- `NO_PROFILE` or `NO_PORT` → step 0.
- `OWNER ...` → step 1.
- A verdict of `wait` and its log tail → step 2.5.
- `LOGIN_FAILED`, `NO_COOKIE`, `CMD_FAILED` or `LOGIN_SKIPPED` → the server is up. Go on from the
  verdict in [`references/login.md`](references/login.md).

Every server this session starts goes through `up` or `serve` and stops through `stop PORT`, a
prototype on another port included. A `pkill -f` by name kills this shell too.

## Back in the middle of a run

After a compaction, a restart or long subagent work, check before you touch the tab:
`plan PORT`, `state PORT show`, and `tabs` with `action: "list"`, `group: "LABEL"`. Re-run only the
step of each dead piece. An app session can expire while the run sits idle, so read `page.url()`
before you take a screenshot.

## 3. Open the tab

`OPEN` is the app URL, or the `open=` URL that `up` printed. With a profile `login` line and no such
URL, first run `login` as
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
   await network.start();
   await page.reload();
   await page.waitForTimeout(1500);
   const errors = (await pageConsole.read({ errorsOnly: true })).entries.map((e) => e.text);
   await pageConsole.stop();
   const failed = (await network.stop()).exchanges
     .filter((x) => x.response?.status >= 400)
     .map((x) => `${x.request.method} ${x.request.url} ${x.response.status}`);
   const user = await page.evaluate(async () => {
     const r = await fetch("/api/auth/get-session");
     return r.ok ? (await r.json())?.user?.username ?? null : null;
   });
   return { url: page.url(), title: await page.title(), errors, failed, user };
   ```

   Keep the 1.5 s wait: the page's own fetches and effects fail after the load, and without the wait
   an error 0.3 s late read as a clean page (6 of 6). `failed` names the request behind a "Failed to
   load resource" line.

   Take the fetch path and the field from the profile's `session` line. Without one, leave
   `user` out.

3. The `url` ended on a login route (`/login`, `/auth`, `/sign-in`, `/entrar`, `/acesso`) →
   [`references/login.md`](references/login.md). Log in before you report anything about the page.
   Any other `url` → report `user`, or the user name the page shows.

## 4. Hand back

1. After a `NO_PROFILE`, write the profile to the file it named, now that the run proved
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
wait: [`references/watcher.md`](references/watcher.md).

- A real error → report it. A one-off blip (DNS, one failed external call, a deprecation
  warning) → ignore it.
- A line that keeps coming and changes nothing the user sees → `state PORT exclude '<literal text
  from the line>'`.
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
- Put dependent steps in one `execute`, press keys instead of clicking, and wait for what the action
  changes on the page:

  ```js
  await page.getByLabel("Email").evaluate((e, v) => {
    e.value = v;
    e.dispatchEvent(new Event("input", { bubbles: true }));
  }, "ana@example.com");
  await page.getByRole("button", { name: "Save" }).press("Enter");
  await page.getByText("Saved").waitFor({ timeout: 10000 });
  ```

  - `press("Enter")` on a button or link, and `press("Space")` on a checkbox, take about 0.16 s.
    `click()` moves the pointer like a person and takes about 1.2 s. Use `click()` when `press` says
    that the element did not take focus, or when the pointer itself is under test.
  - `fill` is fast in a plain field. In an email, login or code field it types key by key (about
    2.4 s), and the focus can open a password manager's popup that blocks the tab. Set the value
    there with `evaluate`, as above, unless the typing itself is under test.
  - Wait with `waitFor`, `page.waitForURL` or `page.waitForFunction`. `page.waitForTimeout` belongs
    in the smoke only: anywhere else it wastes the time or acts on the old page.
- Find the control with `ref("e12")` from `snapshot()`, or `page.getByRole`. `snapshot()` stops at 80
  items: pass `{ find: "text" }` or `{ within: "selector" }` for the rest.
- Judge a layout by measuring it, never by one viewport screenshot:
  [`references/layout.md`](references/layout.md).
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
2. `up PORT --no-login` from the checkout you will serve. After you edit `.env` in this session,
   prefix the command with `set -a; . ./.env; set +a;` (bash, Git Bash on Windows).
3. Reload the tab: `await page.goto("http://PORT.localhost:PORT")` on `tab: "dev-PORT"`, then
   step 3.3 when the URL ends on a login route.

## Shutting down

Server and tab stay up until the user asks for a shutdown. Then follow
[`references/shutdown.md`](references/shutdown.md).

One exception: with less than 4 GiB of memory available, `up` and `serve` first stop servers that
logged requests and then went unused for 2 h, and print `RECLAIMED port=P idle=Nmin dir=D` for each. Name them in the
handback. `up P` from that directory brings one back, with the same port and login. When another
command fails for lack of memory, `reclaim` does the same on its own.
