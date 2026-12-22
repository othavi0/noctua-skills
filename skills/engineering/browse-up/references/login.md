# Logging in

Read this from [`SKILL.md`](../SKILL.md) step 3, or whenever `page.url()` lands on a login route.

Pick the branch by whose credentials they are.

## A test user of this local app

Use this branch for a seeded or fixture user on `PORT.localhost`, when the user asks you to log in
or the repo documents a test login. `login` posts the password from its source to the app and hands
the session cookie to the tab, so the password never reaches a tool call, its result or the page.

1. Build the call from the profile's `login` line, with the user the request names in place of
   the default one. A profile with the old pair `login: fetch POST PATH {username, password}` and
   `users: FILE ...; default user U` means
   `login: PATH -- jq -c --arg u U '{username:$u, password:.[$u]}' FILE`: write that line over
   both in this run. Without a `login` line, find:
   - the sign-in endpoint: the server log or the network panel names it (Better Auth:
     `/api/auth/sign-in/username` or `/sign-in/email`);
   - a command that prints the request body with the password from the project's own source: a
     seed file, a fixture, or an env variable read through the project's runner. It runs from the
     checkout root, and its output goes straight into the request.
2. One shell call:

   ```bash
   node ${CLAUDE_SKILL_DIR}/scripts/dev-up.cjs login PORT /api/auth/sign-in/username -- '<command that prints the body>'
   ```

   Add `--type application/x-www-form-urlencoded` for a form body.
   - `LOGIN http=N cookies=N open=URL` → open `URL` in the tab within 60 s. It serves one visit
     and lands on the app root with the session cookie set. With no tab yet, step 3 of
     [`SKILL.md`](../SKILL.md) opens the tab on it. Else one `execute` on `tab: "dev-PORT"`, with
     the fetch path and the field from the profile's `session` line:

     ```js
     await page.goto("<open URL>", { timeout: 60000 });
     const user = await page.evaluate(async () => {
       const r = await fetch("/api/auth/get-session");
       return r.ok ? (await r.json())?.user?.username ?? null : null;
     });
     return { url: page.url(), user };
     ```

     Past 60 s, or after a failed `goto`, run `login` again.
   - `LOGIN_FAILED http=401` → fix the body once: the field names or the user. Never try a third
     time: apps lock a user after a few failed sign-ins.
   - `LOGIN_FAILED http=403` → the origin variable, as "The login does not hold" says.
   - `LOGIN_FAILED http=403 code=C` with a `C` about something other than the origin (such as
     `BANNED_USER`) → the app blocks this user. Report `C` and ask which user to use. Leave the
     origin variable alone, and do not reactivate the user.
   - `LOGIN_FAILED` with a 5xx → `logs PORT`, and fix the error it shows.
   - `NO_COOKIE`, or an app with no JSON endpoint (a server action, a plain form post) → fill the
     form, below.
   - Any other verdict names its next step.
3. Report the user from the session endpoint, and read nothing else from it. With no session
   endpoint, report the user name the page shows. A run once reported a login as `admin` while
   the page showed `dev`.

Log in as the user the request names. With none named, use the repo's documented default.

### Filling the form

The only use of the secret file. Take the selectors from a `snapshot()` first.

1. Get its path with an `execute` on `tab: "dev-PORT"`: `return files.path("browse-up-PORT.secret");`
2. Write the password there with one shell call, from the same source as above:

   ```bash
   (umask 077; <command that prints the password> > '<path from step 1>')
   ```

   On Windows without Git Bash, in PowerShell:
   `<command that prints the password> | Set-Content -NoNewline -LiteralPath '<path from step 1>'`.
   Redirect the output. Do not print the value, and do not paste it into `code`.
3. One `execute`. It empties the file before it types, and returns nothing read from it:

   ```js
   const secret = (await files.read("browse-up-PORT.secret", "utf8")).trim();
   await files.write("browse-up-PORT.secret", "");
   await page.getByLabel("<user field>").fill("<user>");
   await page.getByLabel("<password field>").fill(secret);
   await page.getByRole("button", { name: "<submit>" }).press("Enter");
   await page.waitForURL((u) => !/login|auth|sign-in|entrar|acesso/.test(String(u)), { timeout: 15000 });
   return { url: page.url(), title: await page.title() };
   ```

   `waitForURL` times out, or the next call says that another extension's popup covers the page
   → the browser asks whether to save the password, and it blocks Browse until that popup closes.
   The login itself may have worked: `logs PORT` shows the sign-in status. Ask the user to
   dismiss the popup, then read `page.url()`. Do not submit again.

## Any other account

A real account, 2FA, a passkey, a captcha or an OAuth screen belongs to the user. Hand the tab
over and wait:

```js
const r = await handoff("Sign in, then click Continue.");
return { outcome: r.outcome, url: page.url() };
```

`outcome` is `continued`, `timeout`, `closed` or `cancelled`. Go on only after `continued`, and
read the page again: it has changed.

## The login does not hold

- The tab logs out by itself, or shows another port's user → the app runs on plain `localhost`.
  Restart on `http://PORT.localhost:PORT`, as [`SKILL.md`](../SKILL.md) says.
- `LOGIN_FAILED http=403`, or a form sign-in answers 403 `Invalid origin` → the auth origin
  variable still names another port. Apply the `warn pinned port` prefix from [`by-hand.md`](by-hand.md) step 2.2 and
  Restart.
- OAuth returns to the production domain → copy the `?code=...` from that URL onto
  `http://PORT.localhost:PORT/<callback route>?code=...` in the same tab. The code works once and
  expires in minutes.
