# noctua-skills

[![skills.sh](https://skills.sh/b/othavi0/noctua-skills)](https://skills.sh/othavi0/noctua-skills)

Six Claude Code skills I use every day, packaged to drop into any project. Each
one started as a bug I hit twice, and gets cut the moment it stops earning its
place.

A skill is a folder with a `SKILL.md`: YAML frontmatter plus instructions. Claude
Code reads the `description` to decide when to reach for it; the body guides the
run. Heavier material loads on demand from `references/`, so the trigger stays
cheap. Fork them. `dev-up` and `browse-up` no longer share a script: `dev-up` keeps
its bash `dev-up.sh`, and `browse-up` runs `dev-up.cjs` on Node. Each reads its own
folder name to pick its cache, so keep those two names.

## Quickstart

```bash
npx skills@latest add othavi0/noctua-skills
```

Pick the skills and the agents you want them on. Add `--global` to install for
every project, or `-s dev-up` for just one. Then run `/reload-skills`, or restart
Claude Code.

Prefer to install by hand? Clone the repo and copy a skill folder into
`~/.claude/skills` (global) or `.claude/skills` (one project).

`dev-up`, `browse-up`, `agent-desktop-omarchy` and `nuvem` are model-invoked. Type them as a slash command
(`/dev-up 3000`) or let Claude reach for them when the task fits the description.
`humanize-pt-br` and `stamp-out` run only when you type them.

## Engineering

**[dev-up](./skills/engineering/dev-up/SKILL.md)** starts when dev servers trip
over each other. Run a few projects at once and the terminals blur together: which
tab is which port, who threw that error. It starts the server on a port you name,
opens one pinned browser tab, logs in a seeded test user without the password
passing through a tool call, and hands control back without disturbing anything
else already running. A hook shows new server errors on your next prompt, so no
watcher runs unless you ask for one. Asked for headless, it starts the server
alone and leaves the browser to `agent-browser`. In a fresh git worktree it checks for missing
`node_modules` first, because a launch that dies on `esbuild: command not found`
costs a full turn. Needs the
[claude-in-chrome](https://code.claude.com/docs/en/chrome) browser connection,
and walks through that one-time setup itself on first run. It does not run in a
Claude Code session in Code Mode, which has no Claude in Chrome; use `browse-up` there.

**[browse-up](./skills/engineering/browse-up/SKILL.md)** is `dev-up` rebuilt on
[Browse](https://opencode.ai/product/browse), after I read every past `dev-up`
session to see where the runs lost time. The server and the port-as-key stay.
The watcher is opt-in: the prompt hook already prints new log errors. A profile
per repo keeps the app directory, the dev command and the login endpoint, and
each worktree keeps its port, so a second run skips the discovery: one `up` starts the server
and logs in. Each checkout gets its own tab group in the browser, named after the repo and the worktree, so the tabs of two projects never share one. The tab is now `dev-PORT`, an id the agent picks, so nothing
tracks a tab id, selects a browser or patches the tab title. A browser call
through Browse measured about 70 ms here, against about 850 ms through Claude in
Chrome. The biggest complaint in those sessions was login: the old skill told me
to type the test password, and I asked the agent to do it eight times. Now the
script posts the password from the project's seed to the app and hands the
session cookie to the tab, so the password reaches neither the conversation nor
the page, and a real account or a 2FA prompt goes back to me
with `handoff`. The skill and its references take 632 lines, against 490 in
`dev-up`, with the rules for driving the tab in `SKILL.md` and the parts a normal run skips (the start by hand, Windows, layout, the log watcher) in `references/`. Needs the Browse extension
and its MCP server (`browse install -a claude`). Runs on Linux and on Windows 10
and 11, with Node 20 or later and no other dependency. On Linux the server runs
as a systemd user unit with a memory cap; on Windows a small supervisor process
restarts it the same way, without the cap. Git Bash is optional there.

**[agent-desktop-omarchy](./skills/engineering/agent-desktop-omarchy/SKILL.md)** exists
because a Wayland desktop has one keyboard, and it is yours.
[agent-desktop](https://agent-browser.dev/desktop) reads and clicks a native app
through the accessibility bus, but on Hyprland it refuses keys, the pointer and a
screenshot of one window. The workaround, giving the app's window the focus and
typing, sent `81/9` plus Enter into the terminal I was working in. The skill
keeps agent-desktop for reading and clicking, and runs the app inside its own
[cage](https://github.com/cage-kiosk/cage) compositor, which has a keyboard of
its own: headless by default, so nothing shows on your screen, or as a window
when you want to watch. A small script types with `wtype` and takes screenshots
with `grim`, and it refuses every call whose socket is not a live cage or is
your own display. It renders on the GPU and sizes the output to the app, so a
screenshot shows the app the way you would see it. An idle headless session
measured 0% CPU. Tested with a Qt, a GTK and an Electron app. Omarchy or another
Hyprland desktop, with `agent-desktop`, `cage`, `wtype` and `grim`.

**[nuvem](./skills/engineering/nuvem/SKILL.md)** exists because a build, an E2E
run and a before-and-after measurement do not fit on a laptop that is also running
everything else. It picks between two clouds. A Claude Code cloud session has about
16 GB, clones the pushed branch and spends the plan's limits: a small script opens
it from the terminal, refuses a commit GitHub does not have, and sends the next
round to the same session, so a fix made here runs there without a new setup. The
repo keeps the one command that prepares the machine, and the skill says how to
write it. A Claude Managed Agents session has up to 8 GB, takes a `git bundle` and
returns a patch, paid by the monthly API credit. There the credit is a hard ceiling:
the script adds what this month's sessions spent and the full cap of the ones still
running, and refuses when the new cap does not fit under the credit and the Console
spend limit, or when it cannot read the spend. Environments and per-repo notes live
in `~/.config/nuvem/`. Linux, `git`, `jq` and `script` (util-linux); reading a
cloud session needs the `claude-code-remote` MCP server, and Managed Agents needs an
API key and `curl`.

**[stamp-out](./skills/engineering/stamp-out/SKILL.md)** exists because agents copy
what they find, so one bad example becomes twenty. It looks for slow patterns that
spread, in any repo: a query per item, wrong indexes, bad caching, work that waits
for no reason, images and pages that load badly, optimistic UI with no way back.
The knowledge is split by stack (Postgres, TypeScript, Next, web UI, Python, Rust)
and only the files for the stack at hand are read. A Python script with no
dependencies finds the candidates: `ast-grep` reads the structure of the code, a
small call graph tells which loops reach a query, one SQL statement reads the
Postgres catalog, and `live` counts the queries a page really ran from an
`auto_explain` log. At most four cheap agents judge what a script cannot decide.
A ledger holds every candidate until it has a measurement, and the report refuses
to close while one is open. You say what is slow in your own words and it picks one of four playbooks: a slow
site, a slow screen or database, a full sweep, or fixing what the last report
found. Type nothing and it asks once. Only the last one changes code: one class per
PR, with a lock that has to fail on a real past error. Needs Python 3.9 or later,
`git` and `ast-grep`, plus `psql` for the database part and a browser for the site.

## Writing

**[humanize-pt-br](./skills/writing/humanize-pt-br/SKILL.md)** exists because
Portuguese prose from an LLM carries tells: inflated vocabulary, negative
parallelism, sycophancy, em-dashes everywhere. The catalogue holds 49 marks
across six families, built from Wikipedia's *Signs of AI writing* adapted to
PT-BR, Strunk, and a few open humanizer catalogues. The nine marks that kept
slipping into published PRs sit in `SKILL.md` itself, and `scripts/scan.py`
catches the mechanical ones (dashes, arrows, "não é X. É Y", bold labels) before
the text goes out. It refuses to invent a fact the source does not carry, and
that includes hours spent and a "never" softened to "rarely". Feed it a sample
of your own writing and it calibrates the voice against that instead of the
defaults.

---

Part of the **noctua** toolset, alongside
[omarchy-agent-bar](https://github.com/othavi0/omarchy-agent-bar).
