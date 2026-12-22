# On Windows

Read this from [`SKILL.md`](../SKILL.md) before the first command.

The script needs Node 20 or later and nothing else:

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
