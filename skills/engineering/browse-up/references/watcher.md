# Watching the server log

Read this from [`SKILL.md`](../SKILL.md) when the user asks to watch the log, or tests in the tab by
hand while you wait.

Load `Monitor` and `TaskStop` with `ToolSearch "select:Monitor,TaskStop"`, then arm one
Monitor: command `watch PORT`, with the script path [`SKILL.md`](../SKILL.md) gives, description
`errors on port PORT`, `timeout_ms: 1800000`. Then `state PORT set watcher_task=<id from the
Monitor's return>`.

- After a `state PORT exclude`, `TaskStop` the watcher and arm it again.
- The Monitor expires after 30 minutes. Let it lapse. That wake-up turn repeats the action that
  waits on the user, or the last result the user has not seen, and nothing about the watcher.
