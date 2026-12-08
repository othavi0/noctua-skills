#!/usr/bin/env bash
# Runs scripts/dev-up.sh against real python http.servers in throwaway git repos.
# Usage: bash evals/dev-up-script.test.sh   (Linux with a systemd user manager: python3, git, ss, curl,
# setsid, timeout; node for the second login responder; docker for bash 3.2)
set -uo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
DU="$HERE/scripts/dev-up.sh"
T=$(mktemp -d); T=$(cd "$T" && pwd -P)
export DEV_UP_CACHE="$T/cache" CLAUDE_CODE_SESSION_ID=session-a
# Ports below the kernel's ephemeral range (32768 up), so an outbound socket never takes one mid-run.
busy() { ss -ltnH "sport = :$1" 2>/dev/null | grep -q .; }
while :; do
  P=$((20000 + RANDOM % 12000)); taken=0
  for i in 0 1 2 3 4 5 6 7; do busy $((P + i)) && taken=1; done
  [ "$taken" = 0 ] && break
done
P2=$((P + 1)); P3=$((P + 2))
fails=0
check() { if [[ "$2" == $3 ]]; then echo "ok   $1"; else echo "FAIL $1: got '$2', want '$3'"; fails=$((fails + 1)); fi; }
serve() { timeout 10 "$DU" serve "$@"; }
active() { systemctl --user is-active "dev-up-$1" 2>/dev/null; }
cleanup() {
  for p in $P $P2 $P3; do
    systemctl --user stop "dev-up-$p" 2>/dev/null; systemctl --user reset-failed "dev-up-$p" 2>/dev/null
    pkill -f "http.server $p" 2>/dev/null
  done
  [ -n "${WATCH:-}" ] && kill -- -"$WATCH" 2>/dev/null
  [ -n "${FAKE:-}" ] && kill "$FAKE" 2>/dev/null
  rm -rf "$T"
}
trap cleanup EXIT
git init -q "$T/app" && cd "$T/app" && git commit -q --allow-empty -m init || exit 1
mkdir -p "$T/bin" "$T/app/node_modules/.bin"
printf '#!/bin/sh\necho caller-path-ok\n' >"$T/bin/only-on-caller-path"
printf '#!/bin/sh\necho local-bin-ok\n' >"$T/app/node_modules/.bin/only-in-node-modules"
chmod +x "$T/bin/only-on-caller-path" "$T/app/node_modules/.bin/only-in-node-modules"

check "owner on a free port" "$("$DU" owner $P)" "FREE"
"$DU" state $P init >/dev/null
# shellcheck disable=SC2016 # $DEV_UP_PROBE must expand inside the unit, not here
out=$(PATH="$T/bin:$PATH" DEV_UP_PROBE=probe-xyz serve $P -- 'only-on-caller-path; only-in-node-modules; echo "probe=$DEV_UP_PROBE"; exec python3 -m http.server '$P 2>&1)
check "serve returns once the unit runs" "$(printf '%s' "$out" | head -1)" "STARTED unit=dev-up-$P *"
check "the server runs as a systemd user unit" "$(active $P)" "active"
check "serve without --mem caps RAM at 8G and swap at 1G" "$(systemctl --user show -p MemoryMax -p MemorySwapMax --value "dev-up-$P" | tr '\n' ' ')" "8589934592 1073741824 "
check "wait on a healthy server" "$("$DU" wait $P | head -1)" "READY http=200"
check "the unit gets the caller's PATH, env and node_modules/.bin" "$(grep -E 'ok$|^probe=' "$DEV_UP_CACHE/$P.log" | tr '\n' ' ')" "caller-path-ok local-bin-ok probe=probe-xyz "
check "owner names the listener pid and who started it" "$("$DU" owner $P)" "BUSY pid=$(pgrep -f "http.server $P" | head -1) cwd=$T/app mine=yes via=dev-up state=mine"
check "owner exits 0 when this checkout serves the port" "$("$DU" owner $P >/dev/null; echo "exit=$?")" "exit=0"
check "preflight names the port this directory already serves" "$("$DU" preflight "$T/app")" "*warn served: this directory already serves port $P (pid *)*"
check "state show sees the unit" "$("$DU" state $P show | grep -o 'server_alive=[a-z]*')" "server_alive=yes"
"$DU" state $P set watcher_task=b123 tab_id=77
check "init keeps this session's state" "$("$DU" state $P init | head -1)" "kept:*"
check "init kept the fields" "$("$DU" state $P get watcher_task),$("$DU" state $P get tab_id)" "b123,77"
check "state refuses an unknown key" "$("$DU" state $P set mode=headed 2>&1; echo "exit=$?")" "*unknown key 'mode'*exit=2"
check "owner from another session says state=other" "$(CLAUDE_CODE_SESSION_ID=session-b "$DU" owner $P)" "*state=other"
check "serve refuses a bound port and names owner" "$("$DU" serve $P -- true 2>&1; echo "exit=$?")" "*already bound; nothing started: run owner $P*exit=3"
check "state refuses a placeholder task id" "$("$DU" state $P set watcher_task=PENDING 2>&1; echo "exit=$?")" "*exit=3"

"$DU" state $P exclude 'type is invalid (expected' >/dev/null
setsid "$DU" watch $P >"$T/events" & WATCH=$!
sleep 1
check "unwatched is silent while the watcher lives" "$("$DU" unwatched)" ""
{
  echo ' GET /login?error=access_denied 200 in 12ms'
  echo '127.0.0.1 - - "GET /favicon.ico HTTP/1.1" 404 -'
  echo 'Error: NEXT_REDIRECT'
  echo 'npm error signal SIGTERM'
  echo 'Error: type is invalid (expected a string)'
  echo 'TypeError: boom'
} >>"$DEV_UP_CACHE/$P.log"
sleep 1
check "watch passes only the real error, excludes are literal" "$(cat "$T/events")" "TypeError: boom"
kill -- -"$WATCH"; WATCH=""; sleep 0.5
{
  echo 'Error: type is invalid (expected a number)'
  echo 'ReferenceError: late is not defined'
} >>"$DEV_UP_CACHE/$P.log"
out=$("$DU" unwatched)
check "unwatched prints the errors logged since the last prompt" "$out" "dev-up: port $P logged errors since the last prompt:*TypeError: boom*ReferenceError: late is not defined"
check "unwatched never asks for a re-arm" "$(printf '%s' "$out" | grep -ciE 're-arm|no live watcher')" "0"
check "unwatched applies the excludes" "$(printf '%s' "$out" | grep -c 'type is invalid')" "0"
check "unwatched prints each error once" "$("$DU" unwatched)" ""
check "unwatched ignores another session" "$(CLAUDE_CODE_SESSION_ID=session-b "$DU" unwatched)" ""
"$DU" state $P pause >/dev/null
echo 'TypeError: during an edit round' >>"$DEV_UP_CACHE/$P.log"
check "unwatched stays quiet while paused" "$("$DU" unwatched)" ""

mkdir "$T/gone"
(cd "$T/gone" && exec python3 -m http.server $P2 >/dev/null 2>&1) & ORPHAN=$!
for _ in $(seq 20); do ss -ltnH "sport = :$P2" | grep -q . && break; sleep 0.25; done
rm -rf "$T/gone"
check "owner flags a server whose worktree was deleted" "$("$DU" owner $P2)" "BUSY pid=$ORPHAN cwd=$T/gone (deleted) mine=orphan *"
check "stop takes an orphan down without --force" "$("$DU" stop $P2)" "STOPPED orphan pid=$ORPHAN cwd=$T/gone (deleted)"
check "and frees its port" "$("$DU" owner $P2)" "FREE"

(cd "$T" && exec python3 -m http.server $P2 >/dev/null 2>&1) &
for _ in $(seq 20); do ss -ltnH "sport = :$P2" | grep -q . && break; sleep 0.25; done
check "stop refuses a listener serve did not start" "$("$DU" stop $P2 2>&1; echo "exit=$?")" "*exit=3"
check "serve refuses and wait reports it" "$("$DU" serve $P2 -- true 2>/dev/null; "$DU" wait $P2 | tr '\n' ' ')" "DIED*port $P2 is already bound*"
check "stop --force frees a foreign listener" "$("$DU" stop $P2 --force)" "STOPPED"

mkdir "$T/live (deleted)"
(cd "$T/live (deleted)" && exec python3 -m http.server $P2 >/dev/null 2>&1) &
for _ in $(seq 20); do ss -ltnH "sport = :$P2" | grep -q . && break; sleep 0.25; done
check "a live dir named '* (deleted)' is not an orphan" "$("$DU" owner $P2)" "*mine=no*"
check "owner exits 1 for a foreign listener" "$("$DU" owner $P2 >/dev/null; echo "exit=$?")" "exit=1"
check "and stop still asks before killing it" "$("$DU" stop $P2 2>&1; echo "exit=$?")" "*exit=3"
"$DU" stop $P2 --force >/dev/null

setsid "$DU" watch $P >"$T/events" & WATCH=$!
sleep 1
systemctl --user stop "dev-up-$P" 2>/dev/null
for _ in $(seq 30); do grep -q 'SERVER DOWN' "$T/events" && break; sleep 0.25; done
check "watch reports SERVER DOWN when the unit stops" "$(cat "$T/events")" "*dev-up: SERVER DOWN on port $P*"
serve $P -- "python3 -m http.server $P" >/dev/null 2>&1
"$DU" wait $P >/dev/null
sleep 2 # the probe polls each second for the server coming back; a real server stays up longer
systemctl --user stop "dev-up-$P" 2>/dev/null
for _ in $(seq 40); do [ "$(grep -c 'SERVER DOWN' "$T/events")" -ge 2 ] && break; sleep 0.25; done
check "the same watcher reports a second fall after a restart" "$(grep -c 'SERVER DOWN' "$T/events")" "2"
kill -- -"$WATCH"; WATCH=""
serve $P -- "python3 -m http.server $P" >/dev/null 2>&1
"$DU" wait $P >/dev/null
check "stop frees the server serve started" "$("$DU" stop $P)" "STOPPED"
check "stop removes the unit" "$(active $P)" "inactive"
: >"$DEV_UP_CACHE/$P.pid"
check "unwatched reports a dead server once, naming this skill" "$("$DU" unwatched)" "*server on port $P is down*run /dev-up $P to bring it back*"
check "and then clears its state" "$("$DU" unwatched)" ""
check "the server-down branch removes the hook offset and the legacy pid file" "$(ls "$DEV_UP_CACHE/$P.hookoff" "$DEV_UP_CACHE/$P.state" "$DEV_UP_CACHE/$P.pid" 2>/dev/null)" ""

systemd-run --user --quiet --unit="dev-up-$P" false
for _ in $(seq 20); do [ "$(active $P)" = failed ] && break; sleep 0.25; done
check "serve replaces a failed leftover unit" "$(serve $P -- "exec python3 -m http.server $P" 2>&1)" "STARTED unit=dev-up-$P *"
"$DU" wait $P >/dev/null; "$DU" stop $P >/dev/null; systemctl --user reset-failed "dev-up-$P" 2>/dev/null

"$DU" state $P init >/dev/null
printf 'DEV_UP_ENVPORT=%s\n' "$P" >"$T/app/.env"
# shellcheck disable=SC2016 # the unit's bash expands these, not this shell and not systemd
serve $P -- 'X=v; echo "x=${X} pid=$$"; set -a; . ./.env; set +a; exec python3 -m http.server ${DEV_UP_ENVPORT}' >/dev/null 2>&1
check "the port read from .env reaches the server" "$("$DU" wait $P | head -1)" "READY http=200"
check "bash, not systemd, expands \${VAR} and \$\$" "$(grep '^x=' "$DEV_UP_CACHE/$P.log")" "x=v pid=[0-9]*"
# A daemon-reload rewrites the transient unit. systemd 262 doubled every $$ in it, so the unit's
# bash read $$DEV_UP_LOG as its pid plus a name and wrote a stray file in the app's directory.
systemctl --user daemon-reload
kill -KILL "$(pgrep -f "http.server $P" | head -1)"
for _ in $(seq 40); do [ "$(grep -c '^x=v pid=[0-9]' "$DEV_UP_CACHE/$P.log")" -ge 2 ] && break; sleep 0.25; done
check "after a daemon-reload, a fall logs its real result" "$(grep '^dev-up: server exited' "$DEV_UP_CACHE/$P.log")" "dev-up: server exited result=signal code=killed status=KILL"
check "and bash still expands the command on the restart" "$(grep -c '^x=v pid=[0-9]' "$DEV_UP_CACHE/$P.log")" "2"
"$DU" wait $P >/dev/null
"$DU" stop $P >/dev/null
check "a stop after a daemon-reload logs nothing and leaves no file in the app" "$(grep -c '^dev-up: server exited' "$DEV_UP_CACHE/$P.log") $(ls "$T/app" | grep -c 'DEV_UP\|SERVICE_RESULT')" "1 0"
check "stop removes the command file" "$(ls "$DEV_UP_CACHE/$P.cmd" 2>/dev/null)" ""

echo 30 >"$DEV_UP_CACHE/$P.hookoff"
serve $P -- "echo 'ReferenceError: x is not defined at boot'; exec python3 -m http.server $P" >/dev/null 2>&1
"$DU" wait $P >/dev/null
check "after a restart the hook reads the new log from its start" "$("$DU" unwatched)" "*ReferenceError: x is not defined at boot*"
mv "$DEV_UP_CACHE/$P.log" "$T/log.bak"
check "the hook writes nothing to stderr when the log is gone" "$("$DU" unwatched 2>&1 >/dev/null)" ""
mv "$T/log.bak" "$DEV_UP_CACHE/$P.log"
"$DU" stop $P >/dev/null

serve $P -- "trap '' TERM; exec python3 -m http.server $P" >/dev/null 2>&1
"$DU" wait $P >/dev/null
t0=$(date +%s%N); out=$("$DU" stop $P); t1=$(date +%s%N)
check "stop sends SIGINT: a server that ignores SIGTERM is gone in under 3 s" "$out $(((t1 - t0) / 1000000 < 3000))" "STOPPED 1"
serve $P -- "trap '' TERM INT; exec python3 -m http.server $P" >/dev/null 2>&1
"$DU" wait $P >/dev/null
t0=$(date +%s); out=$("$DU" stop $P); t1=$(date +%s)
check "a server that ignores SIGINT and SIGTERM still dies by SIGKILL after the 10 s timeout" "$out $((t1 - t0 >= 9 && t1 - t0 <= 15))" "STOPPED 1"
"$DU" state $P rm

serve $P -- "echo starting; sleep 1; exit 1" >/dev/null 2>&1
check "wait reports a death the log never names" "$("$DU" wait $P | head -1)" "DIED"
serve $P -- "echo '[0] tailwind exited with code 1'; sleep 1; exec python3 -m http.server $P" >/dev/null 2>&1
check "wait ignores scary text from a live server" "$("$DU" wait $P | head -1)" "READY http=200"
"$DU" stop $P >/dev/null

serve $P -- "sleep 2; exec python3 -m http.server $P" >/dev/null 2>&1
sleep 0.5
check "stop catches a server that has not bound yet" "$("$DU" stop $P)" "STOPPED"
sleep 2.5
check "and it never binds later" "$("$DU" owner $P)" "FREE"

setsid "$DU" watch $P >/dev/null 2>&1 & W2=$!
sleep 1; kill -TERM "$W2"; sleep 0.5
check "a stopped watcher leaves no tail behind" "$(pgrep -f "tail -n 0 -F $DEV_UP_CACHE/$P.log" | wc -l)" "0"

git -C "$T/app" worktree add -q .claude/worktrees/wt 2>/dev/null
serve $P3 --dir "$T/app/.claude/worktrees/wt" --mem 64M --swap 32M -- "python3 -m http.server $P3" >/dev/null 2>&1
"$DU" wait $P3 >/dev/null
check "a nested worktree is not this checkout" "$("$DU" owner $P3)" "*mine=worktree*"
check "--mem becomes the unit's MemoryMax" "$(systemctl --user show -p MemoryMax --value "dev-up-$P3")" "67108864"
check "--swap becomes the unit's MemorySwapMax" "$(systemctl --user show -p MemorySwapMax --value "dev-up-$P3")" "33554432"
"$DU" state $P3 init >/dev/null; : >"$DEV_UP_CACHE/$P3.hookoff"; : >"$DEV_UP_CACHE/$P3.pid"
"$DU" stop $P3 >/dev/null
serve $P3 --mem none -- "python3 -m http.server $P3" >/dev/null 2>&1
"$DU" wait $P3 >/dev/null
check "--mem none lifts both ceilings" "$(systemctl --user show -p MemoryMax -p MemorySwapMax --value "dev-up-$P3" | tr '\n' ' ')" "infinity infinity "
"$DU" stop $P3 >/dev/null
"$DU" state $P3 rm
check "state rm removes the hook offset and the legacy pid file" "$(ls "$DEV_UP_CACHE/$P3.hookoff" "$DEV_UP_CACHE/$P3.pid" 2>/dev/null)" ""

printf '%s\n' 'DATABASE_URL=postgresql://u:hunter2@localhost:54322/db' 'export NEXTAUTH_URL=http://localhost:3001' 'NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321' >"$T/app/.env"
out=$("$DU" preflight "$T/app")
check "preflight warns about the app origin" "$out" "*NEXTAUTH_URL expects port 3001*"
check "preflight leaves local services alone" "$(printf '%s' "$out" | grep -c SUPABASE)" "0"
check "preflight never prints a secret or a database url" "$(printf '%s' "$out" | grep -cE 'hunter2|DATABASE_URL')" "0"

export HOME="$T/home"; unset DEV_UP_CACHE CLAUDE_CODE_SESSION_ID
mkdir -p "$HOME"
CLAUDE_CODE_SESSION_ID=session-h "$DU" state $P init >/dev/null
hook=$(sed -n "s/^ *command: '\(.*\)'$/\1/p" "$HERE/SKILL.md")
check "the hook reaches the script through the cache pointer" "$(printf '{"session_id":"session-h"}' | bash -c "$hook")" "*server on port $P is down*"
check "the hook is silent for other sessions" "$(printf '{"session_id":"session-x"}' | bash -c "$hook")" ""
# A listener that is an ancestor of the script (the agent harness) is not this checkout's server.
PH=$((P + 7))
out=$(cd "$T/app" && python3 - "$DU" "$PH" <<'PY'
import socket, subprocess, sys
du, port = sys.argv[1], sys.argv[2]
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", int(port))); s.listen()
for args in (["owner", port], ["preflight"], ["preflight", "--dir", "."]):
    r = subprocess.run(["bash", du, *args], capture_output=True, text=True)
    print(args[0], "|", " ".join(l for l in r.stdout.splitlines() if l.startswith(("BUSY", "warn served", "ok checkout"))))
PY
)
check "owner calls a harness listener foreign" "$(printf '%s\n' "$out" | sed -n 1p)" "owner | BUSY pid=* mine=no via=other *"
check "preflight skips a harness listener" "$(printf '%s\n' "$out" | sed -n 2p)" "preflight | ok checkout $T/app worktree=no"
check "preflight takes --dir" "$(printf '%s\n' "$out" | sed -n 3p)" "preflight | ok checkout $T/app worktree=no"
export DEV_UP_CACHE="$T/cache2" CLAUDE_CODE_SESSION_ID=session-a; cd "$T/app"
"$DU" state $P3 init >/dev/null
check "port names the port this checkout used last" "$("$DU" port)" "PORT $P3"
check "port has none for another checkout" "$(mkdir -p "$T/fresh" && cd "$T/fresh" && "$DU" port; echo "exit=$?")" "NO_PORT*exit=1"
check "profile has none at first and names the file" "$("$DU" profile; echo "exit=$?")" "NO_PROFILE file=$DEV_UP_CACHE/profiles/*.md*exit=1"
echo "app_dir: ." >"$("$DU" profile | sed 's/^NO_PROFILE file=//')"
check "profile prints the file once written" "$("$DU" profile | tr '\n' ' ')" "PROFILE file=*.md app_dir: . "
echo old >"$DEV_UP_CACHE/1.log"; touch -d '9 days ago' "$DEV_UP_CACHE/1.log"; echo new >"$DEV_UP_CACHE/2.log"
out=$("$DU" gc)
check "gc removes a port that is down and old" "$out" "*REMOVED port=1*"
check "gc keeps a recent port" "$(ls "$DEV_UP_CACHE/2.log" "$DEV_UP_CACHE/1.log" 2>/dev/null | wc -l)" "1"
check "gc keeps the profile and the ports file" "$("$DU" profile | head -1) $("$DU" port)" "PROFILE * PORT $P3"
check "port START names the first free port for a new checkout" "$(mkdir -p "$T/fresh" && cd "$T/fresh" && "$DU" port $P3; echo "exit=$?")" "NO_PORT next=$P3*exit=1"
check "plan prints the remembered port, the group, its owner and the profile last" "$("$DU" plan | tr '\n' ' '; echo "exit=$?")" "PORT $P3 GROUP label=app OWNER FREE PROFILE file=*.md app_dir: . exit=0"
check "plan with no port and no profile omits OWNER" "$(cd "$T/fresh" && "$DU" plan | tr '\n' ' '; echo "exit=$?")" "NO_PORT GROUP label=fresh NO_PROFILE file=*exit=0"
printf 'port: %s\n' $P3 >"$(cd "$T/fresh" && "$DU" profile | sed 's/^NO_PROFILE file=//')"
check "plan names next= from the profile's port and its owner" "$(cd "$T/fresh" && "$DU" plan | tr '\n' ' ')" "NO_PORT next=$P3 GROUP label=fresh OWNER FREE PROFILE file=* port: $P3 "
check "plan rejects a port that is not a number" "$("$DU" plan x 2>&1; echo "exit=$?")" "*PORT must be a number*exit=2"
check "no log names serve as the next step" "$("$DU" logs 1 2>&1; echo "exit=$?")" "*no log for port 1*serve 1*exit=1"
"$DU" state $P3 rm
# login: a fake app answers a sign-in POST with two cookies, one HttpOnly, when the password,
# the content type and the Origin are right, and 401 otherwise.
PA=$((P + 3)); PF=$((P + 4))
printf 'hunter2' >"$T/app/.secret"
python3 - "$PA" >/dev/null 2>&1 <<'PY' &
import http.server, json, sys
port = int(sys.argv[1])
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length", 0)))
        if self.path == "/form":
            ok = self.headers.get("content-type") == "application/x-www-form-urlencoded" and body == b"user=u&pass=hunter2"
        else:
            ok = self.headers.get("content-type") == "application/json" and json.loads(body or b"{}").get("password") == "hunter2"
        ok = ok and self.headers.get("origin") == "http://%d.localhost:%d" % (port, port)
        if self.path == "/banned":
            out = b'{"code":"BANNED_USER","message":"tok-s3cr3t"}'
            self.send_response(403); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
            return
        self.send_response(200 if ok else 401)
        if ok and self.path != "/nocookie":
            self.send_header("Set-Cookie", "session_token=tok-s3cr3t; Path=/; HttpOnly; SameSite=Lax")
            self.send_header("Set-Cookie", "session_data=dat-s3cr3t; Path=/; SameSite=Lax")
        out = b'{"token":"tok-s3cr3t"}'
        self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
PY
FAKE=$!
for _ in $(seq 20); do ss -ltnH "sport = :$PA" | grep -q . && break; sleep 0.25; done
check "plan PORT takes the argument and prints its owner" "$("$DU" plan $PA | tr '\n' ' '; echo "exit=$?")" "PORT $PA GROUP label=app OWNER BUSY pid=$FAKE * PROFILE file=*exit=0"
# shellcheck disable=SC2016 # the login command's shell reads the secret, not this one
JSON='printf "{\"username\":\"u\",\"password\":\"%s\"}" "$(cat .secret)"'
out=$("$DU" login $PA /api/sign-in -- "$JSON" 2>&1); rc=$?
printf '%s\n' "$out" >"$T/login-out"
check "login posts the body and prints the responder URL" "$out exit=$rc" "LOGIN http=200 cookies=2 open=http://$PA.localhost:*/ exit=0"
check "login leaves no file with the headers" "$(ls "$DEV_UP_CACHE" | grep -c login)" "0"
url=${out##*open=}
relay=$(curl -s --noproxy '*' --max-time 5 -D - -o /dev/null "$url" | tr -d '\r')
check "the responder answers 302" "$(printf '%s\n' "$relay" | head -1)" "HTTP/1.? 302 *"
check "with both cookies verbatim" "$(printf '%s\n' "$relay" | sed -n 's/^[Ss]et-[Cc]ookie: //p' | tr '\n' '|')" "session_token=tok-s3cr3t; Path=/; HttpOnly; SameSite=Lax|session_data=dat-s3cr3t; Path=/; SameSite=Lax|"
check "and the app root as Location, never cached" "$(printf '%s\n' "$relay" | grep -iE '^(location|cache-control):' | sort | tr '\n' '|')" "Cache-Control: no-store|Location: http://$PA.localhost:$PA/|"
sleep 0.3
check "a second GET finds nothing listening" "$(curl -s --noproxy '*' --max-time 3 -o /dev/null -w '%{http_code}' "$url")" "000"
out=$("$DU" login $PA /api/sign-in -- 'printf "{\"password\":\"wrong\"}"' 2>&1); rc=$?
printf '%s\n' "$out" >>"$T/login-out"
check "a 401 gives LOGIN_FAILED and exit 1" "$out exit=$rc" "LOGIN_FAILED http=401 exit=1"
out=$("$DU" login $PA /banned -- "$JSON" 2>&1); rc=$?
printf '%s\n' "$out" >>"$T/login-out"
check "a 403 with a JSON code names it and nothing else of the body" "$out exit=$rc" "LOGIN_FAILED http=403 code=BANNED_USER exit=1"
check "a failed login leaves no file with the headers" "$(ls "$DEV_UP_CACHE" | grep -c login)" "0"
out=$("$DU" login $PA /nocookie -- "$JSON" 2>&1); rc=$?
printf '%s\n' "$out" >>"$T/login-out"
check "a 2xx without a cookie gives NO_COOKIE and exit 1" "$out exit=$rc" "NO_COOKIE http=200 exit=1"
# shellcheck disable=SC2016
out=$("$DU" login $PA /form --type application/x-www-form-urlencoded -- 'printf "user=u&pass=%s" "$(cat .secret)"' 2>&1); rc=$?
printf '%s\n' "$out" >>"$T/login-out"
check "--type sets the content type of the post" "$out exit=$rc" "LOGIN http=200 cookies=2 open=* exit=0"
curl -s --noproxy '*' --max-time 5 -o /dev/null "${out##*open=}"
check "a failing command posts nothing: CMD_FAILED" "$("$DU" login $PA /api/sign-in -- 'exit 4' 2>&1; echo "exit=$?")" "CMD_FAILED exit=4*exit=1"
check "login on a port nothing listens on is a negative verdict" "$("$DU" login $PF /api/sign-in -- "$JSON" 2>&1; echo "exit=$?")" "FREE*exit=1"
python3 -c 'import socket, sys
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", int(sys.argv[1]))); s.listen()
c, _ = s.accept(); c.close()' $PF &
for _ in $(seq 20); do ss -ltnH "sport = :$PF" | grep -q . && break; sleep 0.25; done
check "a POST with no answer says LOGIN_FAILED http=000 and to read logs first" "$("$DU" login $PF /api/sign-in -- "$JSON" 2>&1; echo "exit=$?")" "LOGIN_FAILED http=000 (*logs $PF*exit=1"
mkdir -p "$T/nopy"; printf '#!/bin/sh\nexit 1\n' >"$T/nopy/python3"; chmod +x "$T/nopy/python3"
if command -v node >/dev/null; then
  out=$(PATH="$T/nopy:$PATH" "$DU" login $PA /api/sign-in -- "$JSON" 2>&1); rc=$?
  printf '%s\n' "$out" >>"$T/login-out"
  check "without a working python3 the responder runs on node" "$out exit=$rc" "LOGIN http=200 cookies=2 open=* exit=0"
  relay=$(curl -s --noproxy '*' --max-time 5 -D - -o /dev/null "${out##*open=}" | tr -d '\r')
  check "and hands over the same cookies and Location" "$(printf '%s\n' "$relay" | grep -ciE '^(set-cookie: session_(token|data)=|location: http://'"$PA"'\.localhost:'"$PA"'/$)')" "3"
  check "node names the code of a JSON error too" "$(PATH="$T/nopy:$PATH" "$DU" login $PA /banned -- "$JSON" 2>&1)" "LOGIN_FAILED http=403 code=BANNED_USER"
  check "node leaves no file with the headers either" "$(ls "$DEV_UP_CACHE" | grep -c login)" "0"
else
  echo "skip login on node (no node)"
fi
cp "$T/nopy/python3" "$T/nopy/node"
check "with neither interpreter login refuses before it posts" "$(PATH="$T/nopy:$PATH" "$DU" login $PA /api/sign-in -- "$JSON" 2>&1; echo "exit=$?")" "*python3 or node*exit=3"
check "no login output holds the password, the response body or a cookie value" "$(grep -cE 'hunter2|s3cr3t|token' "$T/login-out")" "0"
if command -v docker >/dev/null && docker image inspect bash:3.2 >/dev/null 2>&1; then
  # bash 3.2 itself on this host, through its own musl loader, so login reaches curl and the app.
  mkdir -p "$T/b32"
  docker run --rm --user "$(id -u):$(id -g)" -v "$T/b32:/out" bash:3.2 \
    sh -c 'cp -L /usr/local/bin/bash /lib/ld-musl-*.so.1 /usr/lib/libncursesw.so.6 /out/'
  b32() { "$T"/b32/ld-musl-*.so.1 --library-path "$T/b32" "$T/b32/bash" "$@"; }
  # shellcheck disable=SC2016
  out=$(b32 -c 'echo "$BASH_VERSION"'; b32 "$DU" login $PA /api/sign-in -- "$JSON" 2>&1; echo "exit=$?")
  check "login works on bash 3.2" "$(printf '%s' "$out" | tr '\n' ' ')" "3.2.* LOGIN http=200 cookies=2 open=* exit=0"
  relay=$(curl -s --noproxy '*' --max-time 5 -D - -o /dev/null "$(printf '%s\n' "$out" | sed -n 's/.*open=//p')" | tr -d '\r')
  check "and its responder sets both cookies" "$(printf '%s\n' "$relay" | grep -ci '^set-cookie: session_')" "2"
else
  echo "skip login on bash 3.2 (no docker image bash:3.2)"
fi
kill "$FAKE"; FAKE=""

check "help prints the whole header" "$("$DU" help | tail -1)" "# Exit codes: *"
check "an unknown command lists every command" "$("$DU" bogus | grep -c 'unwatched')" "1"

if command -v docker >/dev/null && docker image inspect bash:3.2 >/dev/null 2>&1; then
  out=$(docker run --rm -v "$HERE:/dev-up:ro" -e CLAUDE_CODE_SESSION_ID=s bash:3.2 bash -c \
    'export DEV_UP_CACHE=/tmp/c; bash /dev-up/scripts/dev-up.sh state 3000 init >/dev/null && bash /dev-up/scripts/dev-up.sh state 3000 set tab_id=77 watcher_task=b1 && bash /dev-up/scripts/dev-up.sh state 3000 exclude "some (text" >/dev/null && bash /dev-up/scripts/dev-up.sh state 3000 get tab_id' 2>&1)
  check "state works on bash 3.2" "$out" "77"
else
  echo "skip bash 3.2 (no docker image bash:3.2)"
fi

echo "$fails failure(s)"
exit $((fails > 0))
