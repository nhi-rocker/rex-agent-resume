#!/bin/zsh -f
# Exercise the installed Lua action against a disposable Rex server.
set -eu
unsetopt BG_NICE
setopt pipefail
here=${0:A:h}
rex_bin=$(whence -p rex)
tmp=$(mktemp -d /private/tmp/rex-dashboard-XXXXXXXX)
endpoint="unix://$tmp/test.sock"
config="$tmp/config with spaces"
server=

our_server() {
  [[ -n "$server" && $(ps -p "$server" -o ppid=) -eq $$ ]]
}
stop() {
  [[ -n "$server" ]] || return 0
  if our_server; then kill -TERM "$server"; fi
  local pid=$server
  server=
  wait "$pid"
}
cleanup() {
  stop || :
  rm -rf -- "$tmp"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP

cd "$tmp"
mkdir -p "$config"
cp "$here/../lua/agent_resume.lua" "$config/agent_resume.lua"
cp "$here/../lua/dashboard.lua" "$config/agent_resume_dashboard.lua"
print 'require("agent_resume").setup()' > "$config/init.lua"
cp "$config/init.lua" init.original

# The action itself launches "rex do" through the login shell. Keep its
# executable, config and server private across restarts.
ln -s "$rex_bin" "$tmp/rex"
print 'export HOME="$ZDOTDIR" PATH="$ZDOTDIR:/usr/bin:/bin:/usr/sbin"
export REX_CONFIG="$HOME/config with spaces/init.lua" REX_SERVER="unix://$HOME/test.sock"' > .zshenv
cp .zshenv .zlogin
private=(/usr/bin/env -i HOME="$tmp" ZDOTDIR="$tmp" USER="$USER" TMPDIR="$tmp"
         SHELL=/bin/zsh TERM=xterm-256color PATH="$tmp:/usr/bin:/bin:/usr/sbin"
         REX_CONFIG="$config/init.lua" REX_SERVER="$endpoint" "$rex_bin")
cli() { "$private[@]" --server "$endpoint" --autostart=false --timeout 5s "$@"; }
wait_for() {
  repeat 100; do
    our_server || break
    if "$@"; then return 0; fi
    sleep 0.2
  done
  print -u2 "Failed waiting for $*"
  grep -Eo 'reason=[a-z_]+' server.log | tail -5 >&2 || :
  if [[ -n ${dashboard-} ]] && our_server; then
    cli block call -s "$session" -b "$dashboard" process |
      jq '{child:.child.name,foreground:.foreground.name,exit_code:.last_exit.exit_code}' >&2 || :
  fi
  exit 1
}
running() { [[ -S test.sock ]] && cli ls --json >/dev/null 2>&1; }
start() {
  "$private[@]" server run --listen "$endpoint" --state-dir "$tmp/state" \
    --config "$config/init.lua" >server.log 2>&1 &
  server=$!
  wait_for running
}

# In this session the action must add exactly one pane beside the initial shell.
dashboard_present() {
  local id
  id=$(cli block ls -s "$session" --quiet --short=false | grep -Fxv "$anchor") || return 1
  [[ "$id" == block:* && "$id" != *$'\n'* ]] || return 1
  if [[ -z "$dashboard" ]]; then dashboard=$id; fi
  [[ "$id" == "$dashboard" ]]
}
live_frame() {
  cli capture -s "$session" -b "$dashboard" --trim > screen &&
    grep -Eq 'REX +/ +(AGENT +)?RESUME +LIVE' screen &&
    grep -Eq '0 ready +/ +0 to check' screen &&
    grep -Eq "$1 other (panes +.*|/ )Ctrl-C" screen
}
dashboard_selected() {
  cli do agent_resume_status -s "$session" -b "$dashboard" --json |
    jq -e '.state == "selected" and .title == "Selected by Rex: Agent Resume Dashboard"' >/dev/null
}
unselected() {
  cli block call -s "$session" -b "$1" program_resume_records |
    jq -e 'all(.records[]?; .trusted != true and .chosen != true)' >/dev/null
}
restore_setting() {
  cli do agent_resume_restore -s "$session" --json |
    jq -e --argjson wanted "$1" '.enabled == $wanted' >/dev/null
}
foreground_is() {
  cli block call -s "$session" -b "$1" process |
    jq -e --arg name "$2" '.foreground.name == $name' >/dev/null
}

start
created=$(cli new test -c "$tmp" --env "ZDOTDIR=$tmp" --env "HOME=$tmp" --json)
session=$(print -r -- "$created" | jq -er '.session_id')
anchor=$(print -r -- "$created" | jq -er '.initial_windows[0].block_ids[0]')
# Reproduce an old dashboard tab restored as an ordinary shell.
wait_for foreground_is "$anchor" zsh
cli block rename -s "$session" "$anchor" agent_resume_dashboard
dashboard=
cli do agent_resume_dashboard -s "$session"
wait_for dashboard_present
wait_for live_frame 2
foreground_is "$anchor" zsh
print "PASS: palette left the stale shell alone and opened a live dashboard in $dashboard"

# Enable restore while the existing dashboard is running.
unselected "$dashboard"
restore_setting false
cli do agent_resume_restore -s "$session" enabled=true >/dev/null
cli config reload >/dev/null
restore_setting true
wait_for dashboard_selected
cmp init.original "$config/init.lua"
print 'PASS: opt-in selected the running dashboard without changing init.lua'
stop
# Rex 1.0.1 saves timestamps in whole seconds. If the relaunch is detected
# in that same second it can look like the previous attempt (already_tried).
sleep 1
start
wait_for dashboard_present
wait_for foreground_is "$dashboard" rex
wait_for dashboard_selected
cli do agent_resume_dashboard -s "$session" -b "$anchor"
dashboard_present
print 'PASS: palette reuses the restored dashboard'

# The saved screen had at most two panes. A new count in the original
# dashboard proves it redrew after restart, even if Rex restored scrollback.
open_script() {
  cli run -s "$session" -c "$tmp" --focus=false --json -- rex do "$@" | jq -er '.block_ids[0]'
}
cp "$config/agent_resume_dashboard.lua" other.lua
other=$(open_script "$tmp/other.lua" --all)
audit=$(open_script "$config/agent_resume_dashboard.lua" --all audit=true)
wait_for foreground_is "$other" rex
wait_for foreground_is "$audit" rex
wait_for live_frame 4
for id in "$other" "$audit"; do
  unselected "$id"
done
print "PASS: dashboard refreshed in the same pane after restart ($dashboard)"

stop
start
wait_for foreground_is "$dashboard" rex
wait_for dashboard_selected
# Force a new frame before checking the two shells. A transient shell
# during startup would otherwise look like a rejected restore.
cli split -s "$session" -b "$anchor" -c "$tmp" --focus=false \
  --env "ZDOTDIR=$tmp" --env "HOME=$tmp" >/dev/null
wait_for live_frame 5
foreground_is "$other" zsh
foreground_is "$audit" zsh
print 'PASS: only the exact dashboard command survived a second restart'

cli do agent_resume_restore -s "$session" enabled=false >/dev/null
cli config reload >/dev/null
restore_setting false
[[ ! -e "$config/agent_resume_dashboard.restore" ]]
wait_for unselected "$dashboard"
foreground_is "$dashboard" rex
cmp init.original "$config/init.lua"
print 'PASS: opt-out cleared the running dashboard selection without changing init.lua'
