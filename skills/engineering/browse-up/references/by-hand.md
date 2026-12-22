# Starting by hand

Read this from [`SKILL.md`](../SKILL.md) when `up` stops before its `UP` line. Do the step it stopped
at, then run `up` again, or go on here and go to step 3 of `SKILL.md`. Steps 3 and 4 below are the ones in `SKILL.md`.

## 0. Plan

Run `plan`, or `plan PORT` when an argument names the port. It exits 0 and prints:

- `PORT n` → use `n` and say so in one line.
- `NO_PORT next=n` → use `n`: the first port nothing listens on, counting up from the profile's
  `port`. The profile's `port` is where a new checkout starts counting, so it stays as it is
  when this checkout lands on another one.
- `NO_PORT` alone → `plan <the port in the manifest's dev script>`. Ask only when the script
  names none.
- `GROUP label=LABEL` → keep `LABEL` for every `tabs` call.
- `OWNER ...` → step 1.
- `PROFILE file=F` → the lines below it replace steps 2.1 and 2.3 and the discovery in
  [`login.md`](login.md). Replace `PORT` in them with the port. Its `dev`
  line already carries the prefix that a `warn pinned port` asks for.
- `NO_PROFILE file=F` → discover as the steps say, then write `F` in step 4.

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
   node <the script path SKILL.md gives> serve PORT --dir <app dir> -- '<dev command>'
   ```

   `serve` returns `STARTED unit=dev-up-PORT log=FILE`. The service outlives this session's
   background-task limits, and on Linux it is capped at 8G of RAM. After you edit `.env` in this
   session, prefix the command with `set -a; . ./.env; set +a;` (bash, Git Bash on Windows).
5. `wait PORT`, as a foreground shell call with `timeout: 600000`. `READY` → step 3. Any other
   verdict prints the log tail: read it, then
   [`troubleshooting.md`](troubleshooting.md).
