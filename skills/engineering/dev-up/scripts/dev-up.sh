#!/usr/bin/env bash
# dev-up.sh: the mechanical half of the dev-up skill. One dev server per port, one log, one state
# file. It reads which skill it serves from the folder above scripts/ (symlinks resolved), so a copy
# under another skill name keeps its own cache and state keys.
#
# Usage: dev-up.sh <command> [PORT] [args]
#   owner PORT            FREE | BUSY pid=N cwd=DIR mine=yes|worktree|orphan|no|? via=dev-up|other
#                         state=mine|other|none. orphan: the listener's cwd was deleted. Exits 0 on
#                         FREE and on mine=yes, 1 otherwise.
#   preflight [DIR]       what this checkout needs before launch: run/todo/warn lines. warn served:
#                         a listener already runs from DIR. --dir DIR works too. A listener that
#                         is an ancestor of this script is the agent harness: owner says mine=no
#                         for it and preflight skips it
#   serve PORT [--dir DIR] [--mem SIZE] [--swap SIZE] -- CMD
#                         start CMD (one shell string) as the systemd user unit dev-up-PORT, logging
#                         to PORT.log, and return: STARTED unit=dev-up-PORT log=FILE. The unit gets
#                         MemoryMax (default 8G, or DEV_UP_MEM) and MemorySwapMax (default 1G, or
#                         DEV_UP_SWAP); --mem none lifts both. A server that exits with a failure
#                         (an error exit, oom-kill) starts again after 1 s, at most 5 starts in
#                         10 minutes; each fall logs "dev-up: server exited result=R code=C status=S".
#                         A stop logs nothing
#   wait PORT             READY http=N | HTTP_5XX http=N | DIED | BUSY_OTHER pid=N | BOUND_NO_HTTP | TIMEOUT
#   logs PORT [N]         the last N lines of PORT.log (default 40)
#   watch PORT            the Monitor command: new error lines from the log, minus noise and excludes,
#                         and every "dev-up: server exited" line
#   stop PORT [--force]   stop the unit serve started (systemd sends SIGINT, then SIGKILL after
#                         10 s), or an orphan listener: STOPPED | STILL_BOUND. --force: any listener
#   state PORT init | show | get KEY | set KEY=VALUE... | pause | resume | exclude 'TEXT' | rm
#   port [START]          the port this checkout used last, which state init records: PORT n.
#                         With none: NO_PORT next=N (exit 1), the first port nothing listens on,
#                         counting up from START, else from the profile's "port:" line; plain
#                         NO_PORT when neither names one. Each worktree keeps its own port, and
#                         so its own login
#   profile               what a run needs to know about this repo, written once and shared by
#                         every worktree and clone: PROFILE file=F and the file | NO_PROFILE file=F
#                         (exit 1). The agent writes F itself. It holds no password
#   group                 the tab group label of this checkout: GROUP label=L. L is the repo name
#                         (the origin URL's last part, else the main checkout's folder), plus
#                         " · WORKTREE" in a linked worktree, so each checkout gets its own group
#   login PORT PATH [--type T] -- CMD
#                         log the browser in as a seeded test user with no secret in an argument
#                         or in the output. CMD (one shell string, run here) prints the request
#                         body; login POSTs it to http://PORT.localhost:PORT + PATH with
#                         content-type T (default application/json) and the app URL as Origin.
#                         A 2xx with Set-Cookie: LOGIN http=N cookies=N open=URL. Open URL in the
#                         tab within 60 s: a one-shot responder on PORT.localhost sets the
#                         cookies and redirects to the app root. Else LOGIN_FAILED http=N, with
#                         code=CODE when the answer is JSON with a string code field |
#                         NO_COOKIE http=N | CMD_FAILED exit=N | FREE (nothing listens), exit 1.
#                         Needs curl and python3 or node (exit 3)
#   plan [PORT]           port, group, owner and profile in one call, always exit 0: the port line
#                         (PORT n | NO_PORT next=n | NO_PORT; PORT is the argument when given), the
#                         group line, OWNER and the owner line for that port (none after a bare
#                         NO_PORT), then the profile lines, always last
#   gc                    delete the files of ports that are down and untouched for 7 days
#                         (DEV_UP_GC_DAYS): REMOVED port=N lines, then GC removed=N kept=N days=N
#   unwatched             for the UserPromptSubmit hook: this session's dead servers, and the errors
#                         logged since the last prompt when the watcher is gone
#
# Files in ~/.cache/dev-up (dev-up) or ~/.cache/browse-up (browse-up): PORT.log,
# PORT.cmd (the command serve started, which the unit reads),
# PORT.state (session dir watcher_task, plus tab_id under dev-up), PORT.watch (watch), PORT.paused,
# PORT.exclude (fixed strings, one per line), PORT.hookoff (log offset at the last prompt),
# ports (one "PORT<tab>checkout" line per checkout) and profiles/ (one file per repo).
# Exit codes: 0 ok, 1 negative verdict, 2 usage, 3 refused.
set -uo pipefail

SELF=$(readlink -f "$0" 2>/dev/null)
SKILL=$(basename "$(dirname "$(dirname "${SELF:-$0}")")")
if [ "$SKILL" = browse-up ]; then
  CACHE="${DEV_UP_CACHE:-$HOME/.cache/browse-up}" KEYS="session dir watcher_task"
else
  SKILL=dev-up CACHE="${DEV_UP_CACHE:-$HOME/.cache/dev-up}" KEYS="session dir watcher_task tab_id"
fi
ERRORS='[Ee]rror|Exception|Traceback|Failed to compile|unhandled|ECONNREFUSED|EADDRINUSE|panic|FATAL|^dev-up: server exited'
NOISE='NEXT_REDIRECT|PoolError|QueuePool limit|Too many connections|favicon\.ico|SIGTERM|terminated by signal|exit code 143|(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS) [^ ]+( HTTP/[0-9.]+"?)? [23][0-9][0-9]([^0-9]|$)'

say() { printf '%s\n' "$*"; }
usage() { awk 'NR > 1 && !/^#/ { exit } NR > 1' "$0"; }
die() { local code="$1"; shift; say "ERROR: $*" >&2; exit "$code"; }
have() { command -v "$1" >/dev/null 2>&1; }
need_port() { case "${1:-}" in ''|*[!0-9]*) die 2 "PORT must be a number, got '${1:-}'";; esac; }
need_tool() { have ss || have lsof || die 3 "neither ss nor lsof exists; cannot see who holds a port"; }
f() { say "$CACHE/$1.$2"; }
alive() { [ -n "${1:-}" ] && kill -0 "$1" 2>/dev/null; }
session_id() { say "${CLAUDE_CODE_SESSION_ID:-}"; }

bound() {
  if have ss; then [ -n "$(ss -ltnH "sport = :$1" 2>/dev/null)" ]
  else lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; fi
}

listeners() {
  if have ss; then ss -ltnpH 2>/dev/null | awk '{ n = split($4, a, ":"); if (match($0, /pid=[0-9]+/)) print a[n], substr($0, RSTART + 4, RLENGTH - 4) }'
  else lsof -nP -iTCP -sTCP:LISTEN -Fpn 2>/dev/null | awk '/^p/ { pid = substr($0, 2) } /^n/ { n = split($0, a, ":"); print a[n], pid }'; fi | sort -un
}

listener_pid() {
  if have ss; then ss -ltnpH "sport = :$1" 2>/dev/null | grep -oE 'pid=[0-9]+' | head -1 | cut -d= -f2
  else lsof -tnP -iTCP:"$1" -sTCP:LISTEN 2>/dev/null | head -1; fi
}

unit() { say "dev-up-$1"; }
# Alive includes the second between a fall and its restart (activating/auto-restart).
served() {
  case "$(systemctl --user show -p ActiveState --value "$(unit "$1")" 2>/dev/null)" in
    active|activating|deactivating|reloading|refreshing) return 0 ;;
  esac
  return 1
}
restarting() {
  case "$(systemctl --user show -p ActiveState -p SubState --value "$(unit "$1")" 2>/dev/null | tr '\n' /)" in
    */auto-restart*|deactivating/*) return 0 ;;
  esac
  return 1
}
last_fall() { grep '^dev-up: server exited' "$(f "$1" log)" 2>/dev/null | tail -1; }
in_unit() { [ -n "${1:-}" ] && grep -qE "/$(unit "$2")\.service\$" "/proc/$1/cgroup" 2>/dev/null; }
# The agent harness that runs this script can listen on a port of its own from the same directory
# (Claude Code does). It is no dev server: owner calls it foreign and preflight skips it.
ancestor() {
  local p=$$ n=0
  while [ "${p:-0}" -gt 1 ] && [ "$n" -lt 64 ]; do
    [ "$p" = "$1" ] && return 0
    p=$(sed -n 's/^PPid:[[:space:]]*//p' "/proc/$p/status" 2>/dev/null); n=$((n + 1))
  done
  return 1
}
orphan() { case "$1" in *' (deleted)') [ ! -d "$1" ]; return ;; esac; return 1; }

tree() {
  ps -eo pid=,ppid= | awk -v root="$1" '
    { kids[$2] = kids[$2] " " $1 }
    END { q = root; out = root
          while (q != "") { n = split(q, a, " "); q = ""
            for (i = 1; i <= n; i++) { m = split(kids[a[i]], k, " ")
              for (j = 1; j <= m; j++) { out = out " " k[j]; q = q " " k[j] } } }
          print out }'
}

toplevel() { git -C "$1" rev-parse --show-toplevel 2>/dev/null || (cd "$1" && pwd -P); }
common_dir() { git -C "$1" rev-parse --path-format=absolute --git-common-dir 2>/dev/null; }
proc_cwd() { readlink "/proc/$1/cwd" 2>/dev/null || lsof -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p'; }

state_get() { sed -n "s/^$2=//p" "$(f "$1" state)" 2>/dev/null | tail -1; }
state_owner() {
  local s; s=$(state_get "$1" session)
  if [ ! -f "$(f "$1" state)" ]; then say none
  elif [ -n "$s" ] && [ "$s" = "$(session_id)" ]; then say mine
  else say other; fi
}
via() { if in_unit "$1" "$2"; then say dev-up; else say other; fi; }

cmd_owner() {
  local port="$1" pid cwd here mine=no
  need_tool
  bound "$port" || { say FREE; return 0; }
  pid=$(listener_pid "$port")
  [ -n "$pid" ] || { say "BUSY pid=? cwd=? mine=? via=other state=$(state_owner "$port")"; return 1; }
  cwd=$(proc_cwd "$pid")
  here=$(toplevel "$PWD")
  if ancestor "$pid"; then mine=no
  elif orphan "$cwd"; then mine=orphan
  elif [ -n "$cwd" ] && [ "$(toplevel "$cwd")" = "$here" ]; then mine=yes
  elif [ -n "$cwd" ] && [ -n "$(common_dir "$PWD")" ] && [ "$(common_dir "$cwd")" = "$(common_dir "$PWD")" ]; then mine=worktree
  fi
  say "BUSY pid=$pid cwd=${cwd:-?} mine=$mine via=$(via "$pid" "$port") state=$(state_owner "$port")"
  [ "$mine" = yes ]
}

q() { printf '%q' "$1"; }

cmd_preflight() {
  local dir top main wt=no lock="" mgr="" install=""
  dir=$(cd "${1:-$PWD}" && pwd -P) || die 2 "no such dir ${1:-}"
  top=$(toplevel "$dir")
  main=$(git -C "$dir" worktree list --porcelain 2>/dev/null | sed -n '1s/^worktree //p')
  [ -n "$main" ] && [ "$main" != "$top" ] && wt=yes
  say "ok checkout $top worktree=$wt"
  local lport lpid
  while read -r lport lpid; do
    ancestor "$lpid" && continue
    [ "$(proc_cwd "$lpid")" = "$dir" ] && say "warn served: this directory already serves port $lport (pid $lpid)"
  done < <(listeners)

  local d l
  for d in "$dir" "$top"; do
    for l in bun.lock bun.lockb pnpm-lock.yaml yarn.lock package-lock.json; do
      [ -z "$lock" ] && [ -f "$d/$l" ] && lock="$d/$l"
    done
  done
  case "$lock" in
    */bun.lock|*/bun.lockb) mgr=bun; install="bun install --frozen-lockfile" ;;
    */pnpm-lock.yaml) mgr=pnpm; install="pnpm install --frozen-lockfile" ;;
    */yarn.lock) mgr=yarn; install="yarn install --frozen-lockfile" ;;
    */package-lock.json) mgr=npm; install="npm ci" ;;
  esac
  if [ -f "$dir/package.json" ]; then
    grep -E '"dev"[[:space:]]*:' "$dir/package.json" | sed 's/^[[:space:]]*/ok dev script: /'
    if [ -z "$mgr" ]; then say "todo no lockfile found; install the dependencies the way the README says"
    elif [ -d "$dir/node_modules" ]; then say "ok node_modules present, manager $mgr"
    else say "run cd $(q "$(dirname "$lock")") && $install"
    fi
  fi

  if [ -f "$dir/pyproject.toml" ] || [ -f "$dir/requirements.txt" ]; then
    if [ -d "$dir/.venv" ]; then say "ok .venv present; serve puts .venv/bin first on PATH"
    elif [ -f "$dir/uv.lock" ]; then say "run cd $(q "$dir") && uv sync"
    elif [ -f "$dir/requirements.txt" ]; then say "run cd $(q "$dir") && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
    else say "todo create $dir/.venv the way the README says"
    fi
  fi

  if [ "$wt" = yes ]; then
    local rel="${dir#"$top"}" e
    for e in .env .env.local .env.development .env.development.local; do
      { [ -e "$dir/$e" ] || [ ! -f "$main$rel/$e" ]; } && continue
      if git -C "$dir" check-ignore -q "$e"; then say "run ln -s $(q "$main$rel/$e") $(q "$dir/$e")"
      else say "todo $e exists in the main checkout but is not gitignored here; ask before copying it"; fi
    done
  fi

  local file key port
  for file in "$dir"/.env "$dir"/.env.local "$dir"/.env.development "$dir"/.env.development.local; do
    [ -f "$file" ] || continue
    sed -nE 's#^(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)=["'"'"']?https?://(localhost|127\.0\.0\.1):([0-9]+).*#\2 \4#p' "$file" |
      while read -r key port; do
        case "$key" in *SUPABASE*|*API*|*DATABASE*|*DB_*|*REDIS*|*POSTGRES*|*MONGO*) continue ;; esac
        case "$key" in *AUTH*|*SITE*|*APP_URL*|*BASE_URL*|*PUBLIC_URL*|*FRONTEND*|*WEB_URL*|*ORIGIN*|*CALLBACK*|*REDIRECT*) ;; *) continue ;; esac
        say "warn pinned port: $(basename "$file") $key expects port $port"
      done
  done
  return 0
}

cmd_serve() {
  local port="$1" dir="$PWD" mem="${DEV_UP_MEM:-8G}" swap="${DEV_UP_SWAP:-1G}"; shift
  while [ $# -gt 0 ]; do
    case "$1" in
      --dir) dir="${2:-}"; shift 2 ;;
      --mem) mem="${2:-}"; shift 2 ;;
      --swap) swap="${2:-}"; shift 2 ;;
      --) shift; break ;;
      *) die 2 "serve: unknown argument '$1' (the command goes after --)" ;;
    esac
  done
  [ $# -gt 0 ] || die 2 "serve: missing the command after --"
  have systemd-run || die 3 "serve needs a systemd user manager (systemd-run --user)"
  mkdir -p "$CACHE"
  local log; log=$(f "$port" log)
  if bound "$port"; then say "dev-up serve: port $port is already bound; nothing started" >>"$log"; die 3 "port $port is already bound; nothing started: run owner $port to see who holds it"; fi
  served "$port" && die 3 "unit $(unit "$port") is already running; stop $port first"
  cd "$dir" 2>/dev/null || { say "dev-up serve: no such dir $dir" >>"$log"; die 2 "serve: no such dir $dir"; }
  [ -f "$log" ] && mv "$log" "$log.1"
  rm -f "$(f "$port" hookoff)"
  local top v c; top=$(toplevel "$PWD")
  PATH="$PWD/node_modules/.bin:$top/node_modules/.bin:$PATH"
  [ -d .venv/bin ] && PATH="$PWD/.venv/bin:$PATH"
  # A service unit starts from the user manager's environment, not this shell's: copy every
  # exported variable by name. Values stay off the command line; systemd keeps them in the
  # unit's transient file under /run/user, readable only by this user.
  # next dev exits 1 to show an upgrade notice when it sees an agent in the environment (CLAUDECODE,
  # AI_AGENT, which this unit inherits) and starts on the retry; an oom-kill
  # used to leave the port dead. Both come back; a server that falls 5 times in 10 minutes, fast
  # or slow, stays down. ExecStopPost logs why each run ended, except a clean exit and a stop
  # (cmd_stop leaves PORT.stopping while it runs).
  # Neither Exec line carries a $: a daemon-reload rewrites the transient unit with every $$
  # doubled (systemd 262), and the unit's bash then read $$NAME as its pid followed by NAME. The
  # command waits in PORT.cmd, and both lines call this script with the port.
  local self="${SELF:-$0}"
  case "$self" in *[\$\"\\%]*) die 3 "serve: this script's path has a character systemd would expand: $self" ;; esac
  ( umask 077; printf '%s\n' "$*" >"$(f "$port" cmd)" ) || die 3 "cannot write $(f "$port" cmd)"
  # A stop sends SIGINT, the Ctrl-C a dev server is written for. next dev let SIGTERM run out the
  # 10 s and died by SIGKILL (2 of 2 stops; 96 of 172 unit ends in the journal); SIGINT freed the
  # port in 0.24 to 0.29 s (3 of 3). A server that ignores both still gets SIGKILL after 10 s.
  local -a env=() props=(-p KillSignal=SIGINT -p TimeoutStopSec=10 -p Restart=on-failure -p RestartSec=1
    -p StartLimitIntervalSec=600 -p StartLimitBurst=5
    -p "ExecStopPost=$(command -v bash) \"$self\" _exited $port")
  for v in $(compgen -e); do env+=(--setenv="$v"); done
  rm -f "$(f "$port" stopping)"
  # Capped by default: an uncapped dev server grew past 5 GiB of RAM and kept 2 to 3 GiB in swap
  # (measured on two servers, 11 Nov 2026), and four of them left the machine without memory. With
  # MemoryMax alone the server spills into swap without limit, so the swap gets its own ceiling.
  # 8G, not 4G: crm-next's next dev sat at a 4G cap from boot and peaked at 5.7G under 8G, and the
  # journal holds 18 oom-kills of real ports.
  [ -n "$mem" ] && [ "$mem" != none ] && props+=(-p "MemoryMax=$mem" -p "MemorySwapMax=$swap")
  systemctl --user reset-failed "$(unit "$port")" 2>/dev/null
  systemd-run --user --quiet --collect --unit="$(unit "$port")" --working-directory="$PWD" \
    "${env[@]}" "${props[@]}" -- bash "$self" _run "$port" \
    || die 3 "systemd-run could not start $(unit "$port"); it may be half-started: read logs $port, then stop $port before serving again"
  say "STARTED unit=$(unit "$port") log=$log"
}

# The two commands the unit itself runs. _run is ExecStart, _exited is ExecStopPost, where systemd
# sets SERVICE_RESULT, EXIT_CODE and EXIT_STATUS.
cmd_run() {
  local c; c=$(cat "$(f "$1" cmd)") || exit 3
  exec >>"$(f "$1" log)" 2>&1
  eval "$c"
}

cmd_exited() {
  [ "${SERVICE_RESULT:-}" = success ] && return 0
  [ -e "$(f "$1" stopping)" ] && return 0
  say "dev-up: server exited result=${SERVICE_RESULT:-} code=${EXIT_CODE:-} status=${EXIT_STATUS:-}" >>"$(f "$1" log)"
}

cmd_wait() {
  local port="$1" log lp code end i=0
  log=$(f "$port" log)
  end=$(($(date +%s) + 240))
  while :; do
    if ! served "$port"; then
      i=$((i + 1))
      if [ $i -ge 10 ]; then say DIED; tail -20 "$log" 2>/dev/null; return 1; fi
    elif bound "$port"; then
      lp=$(listener_pid "$port")
      if [ -n "$lp" ] && ! in_unit "$lp" "$port"; then say "BUSY_OTHER pid=$lp"; return 1; fi
      break
    fi
    [ "$(date +%s)" -lt "$end" ] || { say TIMEOUT; tail -20 "$log" 2>/dev/null; return 1; }
    sleep 0.5
  done
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 60 --retry 30 --retry-connrefused --retry-delay 1 --retry-max-time 240 "http://localhost:$port/")
  case "$code" in
    ''|000) say BOUND_NO_HTTP; tail -20 "$log"; return 1 ;;
    5*) say "HTTP_5XX http=$code"; tail -20 "$log"; return 1 ;;
    *) say "READY http=$code" ;;
  esac
}

cmd_watch() {
  local port="$1" exc
  mkdir -p "$CACHE"
  say $$ >"$(f "$port" watch)"
  rm -f "$(f "$port" paused)"
  exc=$(f "$port" exclude); [ -f "$exc" ] || : >"$exc"
  : >>"$(f "$port" log)"
  if ! in_unit "$(listener_pid "$port")" "$port"; then
    say "dev-up: port $port was not started by serve; this watcher reports only the server going down"
  fi
  trap 'pkill -P $$ 2>/dev/null; exit 0' TERM INT HUP
  # One report per fall: after a restart binds the port again, the probe watches for the next one.
  # It polls, so a fall within about 1 s of the restart reads as the same fall.
  ( while :; do
      while bound "$port"; do sleep 5; done; say "dev-up: SERVER DOWN on port $port"
      until bound "$port"; do sleep 1; done
    done ) &
  tail -n 0 -F "$(f "$port" log)" 2>/dev/null \
    | grep -E --line-buffered "$ERRORS" \
    | grep -vE --line-buffered "$NOISE" \
    | grep -vF --line-buffered -f "$exc" &
  wait
}

cmd_stop() {
  local port="$1" force="${2:-}" lp cwd="" p i kill=sent
  need_tool
  bound "$port" || served "$port" || { say STOPPED; return 0; }
  lp=$(listener_pid "$port")
  [ -n "$lp" ] && cwd=$(proc_cwd "$lp")
  if served "$port" && { [ -z "$lp" ] || in_unit "$lp" "$port"; }; then
    : >"$(f "$port" stopping)"
    systemctl --user stop "$(unit "$port")" 2>/dev/null
    rm -f "$(f "$port" stopping)"
  elif orphan "$cwd" || [ "$force" = --force ]; then
    [ -n "$lp" ] || die 3 "cannot see the listener's pid (another user's process?)"
    for p in $(tree "$lp"); do kill -TERM "$p" 2>/dev/null; done; kill=no
  else
    die 3 "port $port is held by pid ${lp:-?}, which serve did not start; ask the user, then use --force"
  fi
  for i in $(seq 20); do
    if ! bound "$port" && ! served "$port"; then
      rm -f "$(f "$port" cmd)"
      if orphan "$cwd"; then say "STOPPED orphan pid=$lp cwd=$cwd"; else say STOPPED; fi
      return 0
    fi
    sleep 0.5
  done
  if [ "$kill" = sent ]; then say "STILL_BOUND sigkill=sent (systemd sent SIGINT, then SIGKILL; something respawns it: tell the user)"
  else say "STILL_BOUND sigkill=no (only SIGTERM was sent; it ignores SIGTERM or something respawns it: tell the user)"; fi
  return 1
}

state_write() {
  local sf tmp drop="" kv; sf=$(f "$1" state); shift
  tmp=$(mktemp "$sf.XXXXXX") || die 3 "cannot write $sf"
  for kv in "$@"; do drop="$drop${drop:+|}${kv%%=*}"; done
  { [ -f "$sf" ] && grep -vE "^($drop)=" "$sf"; printf '%s\n' "$@"; } >"$tmp"
  mv "$tmp" "$sf"
}

check_kv() {
  local k="${1%%=*}" v="${1#*=}"
  [ "$k" != "$1" ] || die 2 "expected KEY=VALUE, got '$1'"
  case " $KEYS " in *" $k "*) ;; *) die 2 "unknown key '$k' (known: $KEYS)";; esac
  case "$k" in
    *_task) case "$v" in *[!A-Za-z0-9_-]*|PENDING|pending|pendente) die 3 "$k takes the real task id from the tool's return, got '$v'" ;; esac ;;
  esac
}

cmd_state() {
  local port="$1" op="${2:-show}" sf
  shift; [ $# -gt 0 ] && shift
  mkdir -p "$CACHE"; sf=$(f "$port" state)
  case "$op" in
    init)
      if [ "$(state_owner "$port")" = mine ]; then
        state_write "$port" "dir=$(toplevel "$PWD")"
        say "kept: this session already owns $sf"; cat "$sf"; return 0
      fi
      [ "$(state_get "$port" dir)" = "$(toplevel "$PWD")" ] || rm -f "$(f "$port" exclude)"
      rm -f "$sf" "$(f "$port" paused)"
      state_write "$port" "session=$(session_id)" "dir=$(toplevel "$PWD")"
      port_record "$port"
      cat "$sf" ;;
    get) state_get "$port" "${1:?state PORT get KEY}" ;;
    set)
      [ $# -gt 0 ] || die 2 "state PORT set KEY=VALUE..."
      [ -f "$sf" ] || die 3 "no state for $port; run 'state $port init' first"
      local kv; for kv in "$@"; do check_kv "$kv"; done
      state_write "$port" "$@" ;;
    pause) : >"$(f "$port" paused)"; say "paused: the hook stays quiet until watch runs again" ;;
    resume) rm -f "$(f "$port" paused)"; say "resumed: the hook reports new errors again" ;;
    exclude)
      local text="${1:?state PORT exclude 'TEXT'}" exc; exc=$(f "$port" exclude)
      [ "${#text}" -ge 4 ] || die 2 "exclude takes a literal piece of the log line, at least 4 characters"
      grep -qxF -e "$text" "$exc" 2>/dev/null || say "$text" >>"$exc"
      say "excluded (fixed string): $text" ;;
    show)
      [ -f "$sf" ] || { say "no state for $port"; return 1; }
      cat "$sf"
      local wp; wp=$(cat "$(f "$port" watch)" 2>/dev/null)
      say "server_alive=$(served "$port" && echo yes || echo no) watcher_alive=$(alive "$wp" && echo yes || echo no) paused=$([ -f "$(f "$port" paused)" ] && echo yes || echo no)"
      [ -s "$(f "$port" exclude)" ] && sed 's/^/excluded: /' "$(f "$port" exclude)"
      return 0 ;;
    rm) rm -f "$sf" "$(f "$port" watch)" "$(f "$port" paused)" "$(f "$port" exclude)" "$(f "$port" hookoff)" "$(f "$port" pid)" ;;
    *) die 2 "state: unknown op '$op'" ;;
  esac
}

# The ports file maps each checkout to the port it used last, one "PORT<tab>DIR" line each.
port_record() {
  local pf="$CACHE/ports" top tmp; top=$(toplevel "$PWD")
  tmp=$(mktemp "$pf.XXXXXX") || return 0
  { [ -f "$pf" ] && awk -F'\t' -v d="$top" '$2 != d' "$pf"; printf '%s\t%s\n' "$1" "$top"; } >"$tmp"
  mv "$tmp" "$pf"
}

cmd_port() {
  local port; port=$(awk -F'\t' -v d="$(toplevel "$PWD")" '$2 == d { p = $1 } END { print p }' "$CACHE/ports" 2>/dev/null)
  [ -n "$port" ] && { say "PORT $port"; return 0; }
  port="${1:-$(sed -n 's/^port:[[:space:]]*//p' "$(profile_file)" 2>/dev/null | head -1)}"
  case "$port" in ''|*[!0-9]*) say "NO_PORT"; return 1 ;; esac
  local tries=0
  while bound "$port" && [ "$tries" -lt 100 ]; do port=$((port + 1)); tries=$((tries + 1)); done
  say "NO_PORT next=$port"; return 1
}

cmd_gc() {
  local days="${DEV_UP_GC_DAYS:-7}" p port seen=" " removed=0 kept=0 pf="$CACHE/ports" tmp d
  case "$days" in ''|*[!0-9]*) die 2 "DEV_UP_GC_DAYS must be a number, got '$days'" ;; esac
  for p in "$CACHE"/[0-9]*.*; do
    [ -f "$p" ] || continue
    port=$(basename "$p"); port=${port%%.*}
    case "$port" in *[!0-9]*) continue ;; esac
    case "$seen" in *" $port "*) continue ;; esac
    seen="$seen$port "
    if bound "$port" || served "$port" || [ -n "$(find "$CACHE" -maxdepth 1 -name "$port.*" -mtime -"$days" 2>/dev/null | head -1)" ]; then
      kept=$((kept + 1)); continue
    fi
    rm -f "$CACHE/$port".*
    say "REMOVED port=$port"; removed=$((removed + 1))
  done
  if [ -f "$pf" ] && tmp=$(mktemp "$pf.XXXXXX"); then
    while IFS=$'\t' read -r port d; do [ -d "$d" ] && printf '%s\t%s\n' "$port" "$d"; done <"$pf" >"$tmp"
    mv "$tmp" "$pf"
  fi
  say "GC removed=$removed kept=$kept days=$days"
}

cmd_unwatched() {
  local sid sf port wp log exc off size new
  sid=$(session_id)
  if [ -z "$sid" ] && [ ! -t 0 ]; then
    sid=$(sed -nE 's/.*"session_id"[[:space:]]*:[[:space:]]*"([^"]+)".*/\1/p' | head -1)
  fi
  [ -n "$sid" ] || return 0
  for sf in "$CACHE"/*.state; do
    [ -f "$sf" ] || continue
    port=$(basename "$sf" .state)
    [ "$(state_get "$port" session)" = "$sid" ] || continue
    wp=$(cat "$(f "$port" watch)" 2>/dev/null)
    if bound "$port" || restarting "$port"; then :
    elif served "$port"; then
      say "dev-up: the unit on port $port runs but nothing listens on the port (log: $(f "$port" log))."
    else
      say "dev-up: the server on port $port is down (log: $(f "$port" log)). Its state is cleared; run /$SKILL $port to bring it back."
      last_fall "$port"
      rm -f "$sf" "$(f "$port" watch)" "$(f "$port" paused)" "$(f "$port" hookoff)" "$(f "$port" pid)"
      continue
    fi
    log=$(f "$port" log)
    size=0; [ -f "$log" ] && size=$(wc -c <"$log" | tr -d ' ')
    if ! alive "$wp" && [ ! -f "$(f "$port" paused)" ]; then
      off=$(cat "$(f "$port" hookoff)" 2>/dev/null); off=${off:-0}
      [ "$size" -lt "$off" ] && off=0
      exc=$(f "$port" exclude); [ -f "$exc" ] || : >"$exc"
      new=$(tail -c +"$((off + 1))" "$log" 2>/dev/null | grep -E "$ERRORS" | grep -vE "$NOISE" | grep -vF -f "$exc" | tail -5)
      [ -n "$new" ] && { say "dev-up: port $port logged errors since the last prompt:"; say "$new"; }
    fi
    say "$size" >"$(f "$port" hookoff)"
  done
  return 0
}

# The repo this checkout belongs to, the same in every worktree and clone: the origin URL as
# host/owner/repo, else the git common dir.
repo_key() {
  local top url; top=$(toplevel "$PWD")
  url=$(git -C "$top" config --get remote.origin.url 2>/dev/null)
  if [ -n "$url" ]; then
    url=${url%/}; url=${url%.git}; url=${url#*://}; url=${url#*@}
    case "$url" in *:*) case "${url%%:*}" in */*) ;; *) url="${url%%:*}/${url#*:}" ;; esac ;; esac
    say "$url" | tr '[:upper:]' '[:lower:]'
  else
    say "local$(common_dir "$top" || say "$top")"
  fi
}
profile_file() { local k; k=$(repo_key); say "$CACHE/profiles/$(printf '%s' "$k" | tr -c 'A-Za-z0-9._-' '_').md"; }
cmd_profile() {
  local pf; pf=$(profile_file)
  mkdir -p "$CACHE/profiles"
  [ -s "$pf" ] || { say "NO_PROFILE file=$pf"; return 1; }
  say "PROFILE file=$pf"; cat "$pf"
}
cmd_plan() {
  local line port=""
  if [ -n "${1:-}" ]; then need_port "$1"; line="PORT $1"; port=$1
  else line=$(cmd_port)
    case "$line" in "PORT "*) port=${line#PORT } ;; "NO_PORT next="*) port=${line#NO_PORT next=} ;; esac
  fi
  say "$line"
  cmd_group
  [ -n "$port" ] && say "OWNER $(cmd_owner "$port")"
  cmd_profile
  return 0
}
cmd_group() {
  local top gd cd repo
  top=$(toplevel "$PWD"); gd=$(git -C "$top" rev-parse --path-format=absolute --git-dir 2>/dev/null)
  cd=$(common_dir "$top")
  if git -C "$top" config --get remote.origin.url >/dev/null 2>&1; then repo=$(repo_key); repo=${repo##*/}
  elif [ -n "$cd" ]; then repo=$(basename "$(dirname "$cd")")
  else repo=$(basename "$top"); fi
  if [ -n "$gd" ] && [ "$gd" != "$cd" ]; then say "GROUP label=$repo · $(basename "$top")"; else say "GROUP label=$repo"; fi
}

# The one-shot responder of login. It reads the Set-Cookie lines from the header file, deletes the
# file, listens on a free port of 127.0.0.1 and prints that port, then answers the first GET with
# the cookies and a 302 to the app. It exits after that GET, or after 60 s without one.
RELAY_PY='import os, sys, time, http.server
hdr, target = sys.argv[1], sys.argv[2]
with open(hdr, encoding="latin-1") as fh:
    cookies = [l.split(":", 1)[1].strip() for l in fh if l.lower().startswith("set-cookie:")]
os.unlink(hdr)
done = []
class H(http.server.BaseHTTPRequestHandler):
    timeout = 5
    def do_GET(self):
        self.send_response(302)
        for c in cookies: self.send_header("Set-Cookie", c)
        for k, v in (("Location", target), ("Cache-Control", "no-store"), ("Content-Length", "0")): self.send_header(k, v)
        self.end_headers(); done.append(1)
    def log_message(self, *a): pass
s = http.server.HTTPServer(("127.0.0.1", 0), H)
print(s.server_address[1], flush=True)
end = time.time() + 60
while not done and time.time() < end:
    s.timeout = end - time.time(); s.handle_request()'
RELAY_JS='const http = require("http"), fs = require("fs");
const [hdr, target] = process.argv.slice(1);
const cookies = fs.readFileSync(hdr, "latin1").split(/\r?\n/).filter((l) => /^set-cookie:/i.test(l)).map((l) => l.slice(l.indexOf(":") + 1).trim());
fs.unlinkSync(hdr);
const s = http.createServer((q, r) => {
  if (q.method !== "GET") { r.writeHead(405); r.end(); return; }
  r.writeHead(302, { "Set-Cookie": cookies, Location: target, "Cache-Control": "no-store", "Content-Length": "0" });
  r.end(() => process.exit(0));
});
s.listen(0, "127.0.0.1", () => console.log(s.address().port));
setTimeout(() => process.exit(0), 60000);'
# The probe runs each one: macOS ships a python3 stub that only offers to install the real one.
relay_cmd() {
  if python3 -I -c 'import http.server' >/dev/null 2>&1; then say python3
  elif node -e '' >/dev/null 2>&1; then say node
  else return 1; fi
}

# Prints " code=CODE" when file $2 holds JSON with a string "code" field, read with interpreter $1.
# CODE keeps only [A-Za-z0-9_-], at most 40 characters: nothing else of the answer is printed.
json_code() {
  local c
  if [ "$1" = node ]; then
    c=$(node -e 'try { const c = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8")).code; if (typeof c === "string") process.stdout.write(c) } catch (e) {}' "$2" 2>/dev/null)
  else
    c=$(python3 -I -c 'import json, sys
try: c = json.load(open(sys.argv[1])).get("code")
except Exception: c = None
if isinstance(c, str): sys.stdout.write(c)' "$2" 2>/dev/null)
  fi
  c=$(printf '%s' "$c" | tr -cd 'A-Za-z0-9_-' | cut -c1-40)
  [ -z "$c" ] || printf ' code=%s' "$c"
}

# Logs the tab in with no secret in an argument or in the output. CMD prints the sign-in body, curl
# posts it from stdin and writes the response headers to a 0600 file, and the responder hands their
# Set-Cookie lines to the browser. Cookies ignore the port, so a responder on PORT.localhost sets
# them for the app on PORT.localhost:PORT.
cmd_login() {
  local port="$1" path="${2:-}" type=application/json app relay body code n hdr rp i
  [ $# -ge 2 ] && shift 2
  case "$path" in /*) ;; *) die 2 "login PORT PATH [--type T] -- CMD: PATH starts with /, got '$path'" ;; esac
  while [ $# -gt 0 ]; do
    case "$1" in
      --type) type="${2:-}"; shift 2 ;;
      --) shift; break ;;
      *) die 2 "login: unknown argument '$1' (the command goes after --)" ;;
    esac
  done
  [ $# -gt 0 ] || die 2 "login: missing the command after --"
  need_tool
  have curl || die 3 "login needs curl"
  relay=$(relay_cmd) || die 3 "login needs python3 or node to hand the cookies to the browser"
  bound "$port" || { say "FREE: nothing listens on port $port"; return 1; }
  app="http://$port.localhost:$port"
  body=$(bash -c "$*" </dev/null) || { say "CMD_FAILED exit=$?"; return 1; }
  mkdir -p "$CACHE"
  hdr=$(mktemp "$CACHE/$port.login.XXXXXX") || die 3 "cannot write in $CACHE"
  # shellcheck disable=SC2064 # hdr is local: the trap takes its value now
  trap "rm -f $(q "$hdr") $(q "$hdr.port") $(q "$hdr.body")" EXIT
  code=$(printf '%s' "$body" | curl -s --noproxy '*' --max-time 60 -o "$hdr.body" -D "$hdr" -w '%{http_code}' \
    -H "content-type: $type" -H "Origin: $app" --data-binary @- "$app$path")
  n=$(grep -ci '^set-cookie:' "$hdr")
  case "$code" in 2??) ;; ''|000) say "LOGIN_FAILED http=000 (no answer, so the POST may have reached the app: read logs $port before you try again)"; return 1 ;;
    *) say "LOGIN_FAILED http=$code$(json_code "$relay" "$hdr.body")"; return 1 ;; esac
  [ "$n" -gt 0 ] || { say "NO_COOKIE http=$code"; return 1; }
  if [ "$relay" = node ]; then set -- node -e "$RELAY_JS"; else set -- python3 -I -c "$RELAY_PY"; fi
  # Its own session, so the harness's cleanup of this call does not take it down.
  if have setsid; then set -- setsid "$@"; else set -- nohup "$@"; fi
  "$@" "$hdr" "$app/" </dev/null >"$hdr.port" 2>/dev/null &
  for i in $(seq 50); do
    rp=$(cat "$hdr.port" 2>/dev/null)
    case "$rp" in [0-9]*) break ;; esac
    sleep 0.1
  done
  case "$rp" in
    [0-9]*) say "LOGIN http=$code cookies=$n open=http://$port.localhost:$rp/" ;;
    *) kill "$!" 2>/dev/null; die 3 "the cookie responder did not start; the POST already created a session, so running login again is safe (it makes another one)" ;;
  esac
}

cmd="${1:-}"; [ $# -gt 0 ] && shift
if [ "$cmd" != unwatched ] && [ "$cmd" != _run ] && [ "$cmd" != _exited ] && [ -n "$SELF" ] && [ "$SELF" != "$CACHE/dev-up.sh" ]; then
  mkdir -p "$CACHE" && ln -sf "$SELF" "$CACHE/dev-up.sh"
fi
case "$cmd" in
  owner|serve|wait|logs|watch|stop|state|login|_run|_exited) need_port "${1:-}" ;;
esac
case "$cmd" in
  owner) cmd_owner "$1" ;;
  preflight) [ "${1:-}" = --dir ] && shift; cmd_preflight "${1:-}" ;;
  serve) cmd_serve "$@" ;;
  _run) cmd_run "$1" ;;
  _exited) cmd_exited "$1" ;;
  wait) cmd_wait "$1" ;;
  logs) case "${2:-40}" in ''|*[!0-9]*) die 2 "logs PORT [N]: N must be a number" ;; esac
        tail -n "${2:-40}" "$(f "$1" log)" 2>/dev/null || die 1 "no log for port $1; nothing was served there yet: start it with serve $1" ;;
  watch) cmd_watch "$1" ;;
  stop) cmd_stop "$1" "${2:-}" ;;
  state) cmd_state "$@" ;;
  port) cmd_port "${1:-}" ;;
  profile) cmd_profile ;;
  plan) cmd_plan "${1:-}" ;;
  group) cmd_group ;;
  login) cmd_login "$@" ;;
  gc) cmd_gc ;;
  unwatched) cmd_unwatched ;;
  -h|--help|help|'') usage ;;
  *) say "dev-up: unknown command '$cmd'"; usage; exit 2 ;;
esac
