#!/usr/bin/env bash
# Runs scripts/cloud.sh against a fake claude and a local origin: no network, no session opened.
# Usage: bash evals/cloud-script.test.sh   (needs bash, git, jq, util-linux script)
set -uo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fails=0
# shellcheck disable=SC2053 # the third argument is a glob pattern
check() { if [[ "$2" == $3 ]]; then echo "ok   $1"; else echo "FAIL $1: got '$2', want '$3'"; fails=$((fails + 1)); fi; }

mkdir -p "$T/bin" "$T/config"
cat >"$T/bin/claude" <<'FAKE'
#!/usr/bin/env bash
printf '%s\0' "$@" >"$FAKE_DIR/argv"
[ -t 1 ] && echo tty >"$FAKE_DIR/tty"
if [ "$1" = -p ]; then echo "${FAKE_REPLY:-{\"ok\":true\}}"; else echo "${FAKE_OPEN:-View: https://claude.ai/code/session_abc123?from=cli}"; fi
FAKE
chmod +x "$T/bin/claude"
arg() { tr '\0' '\n' <"$T/argv" | grep -c -- "$1"; }

git init -q --bare "$T/loja.git"
git init -q -b feat "$T/work"
cd "$T/work" || exit 1
git config user.email eval@invalid
git config user.name eval
git remote add origin "$T/loja.git"
git commit -q --allow-empty -m one
cat >"$T/brief.md" <<'BRIEF'
line one
it's $HOME and "quotes"
BRIEF

run() { PATH="$T/bin:$PATH" FAKE_DIR="$T" NUVEM_STATE="$T/state" NUVEM_CONFIG="$T/config" bash "$HERE/scripts/cloud.sh" "$@" 2>&1; }

out=$(run say x hello); code=$?
check "say without a session says so" "$code $out" "3 REFUSED: no session 'x'*"
out=$(run open x "$T/brief.md"); code=$?
check "open refuses a branch GitHub does not have" "$code $out" "3 *push it first*"
git push -q origin feat
out=$(run open x "$T/brief.md"); code=$?
check "open refuses a repo with no environment" "$code $out" "3 *no environment for 'loja'*"
echo "loja env_Test1" >"$T/config/environments"
git commit -q --allow-empty -m two
out=$(run open x "$T/brief.md"); code=$?
check "open refuses a commit that was not pushed" "$code $out" "3 *differ*"
check "nothing was opened by a refusal" "$(ls "$T/argv" 2>/dev/null)" ""
git push -q origin feat
out=$(FAKE_OPEN="Not logged in" run open x "$T/brief.md"); code=$?
check "open fails when claude returns no id" "$code $out" "5 *no session id*Not logged in*"
check "a failed open records nothing" "$(run list)" ""
out=$(run open x "$T/brief.md"); code=$?
check "open prints the id and the link" "$code $out" "0 x session_abc123*https://claude.ai/code/session_abc123"
check "claude ran in a terminal" "$(cat "$T/tty" 2>/dev/null)" "tty"
check "the brief arrives untouched" "$(arg "it's \$HOME and \"quotes\"")" "1"
check "the environment goes in the settings" "$(arg '{"remote":{"defaultEnvironmentId":"env_Test1"}}')" "1"
check "list shows the session" "$(run list)" "x*session_abc123*loja*feat*"
out=$(run open x "$T/brief.md"); code=$?
check "open refuses a name in use" "$code $out" "3 *already exists*"
out=$(run say x "run again"); code=$?
check "say sends to the session" "$code $out $(arg session_abc123)" "0 sent to x session_abc123 1"
out=$(FAKE_REPLY='{"ok":false,"error":"gone"}' run say x "run again"); code=$?
check "say fails when the message is refused" "$code $out" "5 *not sent*gone*"

echo "$fails failure(s)"
[ "$fails" -eq 0 ]
