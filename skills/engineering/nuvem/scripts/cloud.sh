#!/usr/bin/env bash
# Claude Code cloud sessions driver. Run with no arguments to list the commands.
set -euo pipefail
CONFIG="${NUVEM_CONFIG:-$HOME/.config/nuvem}"
STATE="${NUVEM_STATE:-$HOME/.local/state/nuvem}"
SESSIONS="$STATE/cloud.tsv"
ENVIRONMENTS="$CONFIG/environments"

die() { echo "ERROR: $*" >&2; exit 5; }
refuse() { echo "REFUSED: $*" >&2; exit 3; }
id_of() { if [ -f "$SESSIONS" ]; then awk -F'\t' -v n="$1" '$1 == n { id = $2 } END { print id }' "$SESSIONS"; fi; }

open_session() {
  local name="$1" brief="$2" repo branch environment settings line output id
  [ -z "$(id_of "$name")" ] || refuse "session '$name' already exists; send it work with: $0 say $name <message>"
  [ -s "$brief" ] || refuse "missing or empty brief $brief"
  git rev-parse --show-toplevel >/dev/null 2>&1 || refuse "run it from the checkout of the branch the session will clone"
  branch="$(git symbolic-ref -q --short HEAD)" || refuse "detached HEAD; the session clones a branch"
  repo="$(basename "$(git remote get-url origin)" .git)"

  # The session clones from GitHub, so a commit that stayed here would be tested without anyone noticing.
  git fetch -q origin "$branch" 2>/dev/null || refuse "origin has no branch '$branch'; push it first"
  [ "$(git rev-parse HEAD)" = "$(git rev-parse FETCH_HEAD)" ] || refuse "HEAD and origin/$branch differ; push or pull first"
  [ -z "$(git status --porcelain)" ] || echo "WARNING: uncommitted changes stay here; the session sees $(git rev-parse --short HEAD)" >&2

  environment="$([ -f "$ENVIRONMENTS" ] && awk -v r="$repo" '$1 == r { print $2 }' "$ENVIRONMENTS" || true)"
  [[ $environment =~ ^env_[A-Za-z0-9]+$ ]] || refuse "no environment for '$repo' in $ENVIRONMENTS; add a line '$repo env_...' (SKILL.md, First run)"

  # --cloud with a task needs a terminal, and only the settings pick an Anthropic-hosted environment.
  settings="$(jq -nc --arg e "$environment" '{remote: {defaultEnvironmentId: $e}}')"
  printf -v line '%q ' claude --cloud "$(cat "$brief")" --settings "$settings"
  output="$(SHELL=/bin/bash timeout 120 script -qec "$line" /dev/null </dev/null 2>&1)" || die "claude --cloud failed: $output"
  id="$(grep -oE 'session_[A-Za-z0-9]+' <<<"$output" | head -n 1)" || die "no session id in the output; check claude.ai/code before trying again: $output"

  mkdir -p "$STATE"
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$name" "$id" "$repo" "$branch" "$(git rev-parse --short HEAD)" "$(date +%F)" >>"$SESSIONS"
  echo "$name $id"
  echo "https://claude.ai/code/$id"
}

say() {
  local name="$1" message="$2" id reply
  id="$(id_of "$name")"
  [ -n "$id" ] || refuse "no session '$name'; see: $0 list"
  reply="$(claude -p "$message" --cloud "$id" --output-format json </dev/null)" || die "message not sent: $reply"
  jq -e '.ok == true' <<<"$reply" >/dev/null || die "message not sent: $reply"
  echo "sent to $name $id"
}

case "${1:-}:$#" in
open:3) open_session "$2" "$3" ;;
say:3) say "$2" "$3" ;;
list:1) if [ -f "$SESSIONS" ]; then column -t -s $'\t' "$SESSIONS"; fi ;;
*)
  cat >&2 <<EOF
usage: $0 <command>
  open <name> <brief.md>   opens a session on this checkout's pushed branch, in the repo's environment
  say <name> <message>     queues a message in that session and returns
  list                     name, id, repo, branch, commit and date of each session opened here
EOF
  exit 2
  ;;
esac
