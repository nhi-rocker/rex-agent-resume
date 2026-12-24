#!/bin/zsh -f
# Use a private endpoint and signal only the server process started here.
set -eu
unsetopt BG_NICE
setopt pipefail
here=${0:A:h}
binary="$here/../native/out/rex-agent-resume"
rex_bin=$(whence -p rex)
[[ -x "$binary" ]] || { print -u2 'Build the CLI first.'; exit 1; }
tmp=$(mktemp -d /private/tmp/rex-test-XXXXXXXX)
endpoint="unix://$tmp/test.sock"
server=
stop() {
  if [[ -n "$server" ]]; then
    kill -TERM "$server" 2>/dev/null || :
    wait "$server" || :
    server=
  fi
}
cleanup() {
  stop
  rm -rf -- "$tmp"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
cd "$tmp"
sid=$(uuidgen | tr A-F a-f)
cp "$binary" discovery
cp "$here/agy-blood" .
mkdir -p .gemini/antigravity-cli/presence
touch ".gemini/antigravity-cli/presence/$sid.lock"
print 'rex.set("resume.trust.agy", { command = { "agy", "--conversation", rex.match.uuid } })' > init.lua
print 'export HOME="$ZDOTDIR" PATH="$ZDOTDIR:/usr/bin:/bin:/usr/sbin"' > .zshenv
cp .zshenv .zlogin
print 'print -r -- "$REX_BLOCK" > "$ZDOTDIR/ready"' > .zshrc
cc -Wall -Werror -DSID="\"$sid\"" "$here/restart_stub.c" -o agy
private=(/usr/bin/env -i HOME="$tmp" ZDOTDIR="$tmp" USER="$USER" TMPDIR="$tmp"
         SHELL=/bin/zsh TERM=xterm-256color PATH="$tmp:/usr/bin:/bin:/usr/sbin"
         REX_CONFIG="$tmp/init.lua" "$rex_bin")
cli() { "$private[@]" --server "$endpoint" --autostart=false --timeout 5s "$@"; }
wait_for() {
  local op=$1
  repeat 100; do
    if ! kill -0 "$server" 2>/dev/null; then break; fi
    if "$op"; then return; fi
    sleep 0.2
  done
  print -u2 "Failed waiting for $op"
  tail -10 server.log >&2
  exit 1
}
running() { [[ -S test.sock ]] && cli ls --json >/dev/null 2>&1; }
start() {
  "$private[@]" server run --listen "$endpoint" --state-dir "$tmp/state" --config "$tmp/init.lua" >server.log 2>&1 &
  server=$!
  wait_for running
}
shell_ready() { [[ -s ready ]]; }
selected() {
  cli block call -b "$block" program_resume_records |
    jq -e --arg id "$sid" 'any(.records[]?; .chosen and .trusted and .command==["agy","--conversation",$id])' >/dev/null
}
restored() { [[ -s restored ]]; }

start
cli new test -c "$tmp" --env "ZDOTDIR=$tmp" --env "HOME=$tmp" >/dev/null
wait_for shell_ready
block=$(<ready)
[[ "$block" == block:* ]] || exit 1
cli send -b "$block" '[[ "$HOME" == "$ZDOTDIR" && "$(command -v agy)" == "$ZDOTDIR/agy" ]] && "$ZDOTDIR/agy-blood"'
cli send-key -b "$block" enter
wait_for selected
print 'PASS: isolated Rex selected the expected conversation'
stop
start
wait_for restored
printf '%s\n' "$block" --conversation "$sid" | cmp - restored
print 'PASS: same pane and conversation after restart'
