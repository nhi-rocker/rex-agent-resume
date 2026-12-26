#!/bin/zsh -f
set -eu
setopt pipefail
cd "${0:A:h:h}"
if ! command -v rex >/dev/null; then
  print 'SKIP: install Rex CLI to run Lua tests'
  exit 0
fi
tmp=$(mktemp -d "${TMPDIR:-/tmp}/rex lua.XXXXXXXX")
tmp=${tmp:A}
trap 'rm -rf -- "$tmp"' EXIT
cp lua/*.lua "$tmp/"
config="$tmp/init.lua"
check() {
  rex config check "$config" --json > "$tmp/result" || { cat "$tmp/result"; exit 1; }
  jq -e '(.diagnostics | length)==0' "$tmp/result" >/dev/null || { jq .diagnostics "$tmp/result"; exit 1; }
}
check_default_rules() {
  check
  jq -S .resume_rules "$tmp/result" > "$tmp/after"
  cmp "$tmp/before" "$tmp/after"
}
check_dashboard_rule() {
  check
  jq -e --arg script "$tmp/agent_resume_dashboard.lua" '
    [.resume_rules[] | select(.name=="agent_resume_dashboard") | .rule] ==
    [{command:["rex","do",$script,"--all"],detect:true}]
  ' "$tmp/result" >/dev/null
  jq -S '[.resume_rules[] | select(.name!="agent_resume_dashboard")]' "$tmp/result" > "$tmp/after"
  cmp "$tmp/before" "$tmp/after"
}
: > "$config"
check
jq -S .resume_rules "$tmp/result" > "$tmp/before"
print 'require("agent_resume").setup()' > "$config"
check_default_rules
jq -e '
  (.actions | length) == 3 and all(.actions[]; .category=="Agent Resume") and
  (.actions | map({key:.name, value:.title}) | from_entries) == {
    agent_resume_dashboard: "Agent Resume · Open dashboard",
    agent_resume_restore: "Agent Resume · Reopen dashboard on restart",
    agent_resume_status: "Agent Resume · Check current pane"
  }
' "$tmp/result" >/dev/null
print 'require("agent_resume").setup{resume_dashboard=true}' > "$config"
check_dashboard_rule
preference="$tmp/agent_resume_dashboard.restore"
print 'enabled' > "$preference"
print 'require("agent_resume").setup()' > "$config"
check_dashboard_rule
print 'require("agent_resume").setup{resume_dashboard=false}' > "$config"
check_default_rules
print 'enabled\nextra' > "$preference"
print 'require("agent_resume").setup()' > "$config"
check_default_rules
rm "$preference"
print 'require("agent_resume").setup{detect_agy=true,detect_opencode=true,codex_no_daemon=true}' > "$config"
check
jq -e '
  .resume_rules | map({key:.name,value:.rule}) | from_entries |
  .agy.detect and .agy.command==["agy","--conversation",{"match":"uuid"}] and
  .opencode.detect and .opencode.command==["opencode","--session",{"match":"id"}] and
  .opencode.env.OPENCODE_DB=="keep" and .codex.env.CODEX_HOME=="keep" and
  .codex.flags["--no-daemon"]=="keep"
' "$tmp/result" >/dev/null
cp tests/lua_cases.lua "$config"
check
print 'PASS: Lua rules, palette, watcher and dashboard'
