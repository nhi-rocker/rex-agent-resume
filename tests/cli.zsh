# Sourced by sandbox.zsh with a disposable HOME.
[[ -n ${TMPDIR-} && ${TMPDIR} == "/private/tmp/rex tests."* && $HOME == "$TMPDIR/${1-}" && $PWD == "$HOME" ]] || exit 2
install_agents() { "$cli" install --agents codex agy opencode --codex-mode compat "$@" >/dev/null; }
remove_agents() { "$cli" uninstall >/dev/null; }
edit_manifest() { jq "$@" "$manifest" > edited && mv edited "$manifest"; }

install_agents --dry-run
[[ -z $(ls -A) ]] || fail 'dry run created files'
ln -s "$cli" cli
./cli --help | grep 'install' >/dev/null
mkdir -p "${config:h}"
print -rn '# original' > "$login"
print -rn 'local a = 1' > "$config"
install_agents
cp "$login" original
install_agents
cmp "$login" original
[[ $(stat -f %Lp "$root") == 700 && $(stat -f %Lp "$root/bin") == 700 ]]
print 'export B=2' >> "$login"
print 'local b = 2' >> "$config"
remove_agents
remove_agents
[[ ! -e "$root" && $(<"$login") == $'# original\nexport B=2' && $(<"$config") == $'local a = 1\nlocal b = 2' ]]
rm "$login" "$config"
print 'rex.set("resume.trust.agy", false)' > "$config"
reject 'Existing agy' install_agents
[[ ! -e "$login" && ! -e "$root" ]]
rm "$config"
print 'path=("$HOME/.config/rex/bin" $path)' > "$login"
reject 'Existing Rex wrappers' install_agents
rm "$login"
ln -s "$HOME/missing" "$login"
reject 'symlink' install_agents
rm "$login"
export REX_CONFIG="$HOME/$(printf '%0254d' 0)"
reject 'Cannot change' install_agents
[[ ! -e "$login" && ! -e "$root" ]]
unset REX_CONFIG
mkdir -p "$root/bin"
touch "$root/bin/foreign"
reject 'Unmanaged' install_agents
rm "$root/bin/foreign"
export ZDOTDIR="$HOME/zsh" REX_CONFIG="$HOME/custom.lua"
touch "$REX_CONFIG"
install_agents
[[ -f "$ZDOTDIR/.zlogin" && $(stat -f %Lp "$REX_CONFIG") == 600 ]]
remove_agents
[[ ! -e "$ZDOTDIR/.zlogin" && -f "$REX_CONFIG" && ! -s "$REX_CONFIG" ]]
unset REX_CONFIG ZDOTDIR
print 'PASS: dry run, idempotence, newline preservation, collisions, symlinks and rollback'

install_agents
cp "$root/bin/agy" backup
print 'local edit' > "$root/bin/agy"
reject 'Locally edited' remove_agents
cmp -s "$root/bin/agy" backup && fail 'local changes were lost'
cp backup "$root/bin/agy"
edit_manifest --arg key "$login" '.sections[$key].body |= sub("if .*then";"# old version")'
jq -jr --arg key "$login" '.sections[$key].body' "$manifest" > "$login"
install_agents
grep 'REX_BLOCK' "$login" >/dev/null
cp "$login" backup
sed -i '' 's/REX_BLOCK/USER_EDIT/' "$login"
reject 'Modified installation block' remove_agents
cp backup "$login"
edit_manifest 'del(.codex_mode,.sections)'
{ print first; cat backup; print second; } > "$login"
"$cli" install >/dev/null
jq -e '.codex_mode=="compat"' "$manifest" >/dev/null
reject 'Uninstall' "$cli" install --codex-mode native
remove_agents
[[ $(<"$login") == $'first\nsecond' ]]
rm "$login"
# Simulate the previous manifest and an owned legacy monitor, without running it.
"$cli" install --agents agy >/dev/null
rm "$root/resume"
print legacy > "$root/runtime.py"
print old > "$root/bin/agy"
checksum() { openssl dgst -sha256 < "$1" | awk '{print $NF}'; }
edit_manifest --arg a "$(checksum "$root/bin/agy")" --arg b "$(checksum "$root/runtime.py")" \
  '.hashes={"bin/agy":$a,"runtime.py":$b}'
print modified > "$root/runtime.py"
reject 'Locally edited' "$cli" install
[[ $(<"$root/bin/agy") == old && ! -e "$root/resume" ]]
print legacy > "$root/runtime.py"
"$cli" install --dry-run >/dev/null
[[ -f "$root/runtime.py" && ! -e "$root/resume" ]]
"$cli" install >/dev/null
cmp "$root/resume" "$repo/native/out/rex-agent-resume"
[[ ! -e "$root/runtime.py" && $(stat -f %Lp "$root/resume") == 700 ]]
remove_agents
print 'PASS: legacy manifest upgrade, edited-file protection and uninstall'

export REX_BLOCK=block:fixture OSC7577_TOKEN=private-fixture
cat > rex <<'EOF'
#!/bin/sh
cat "$HOME/rules"
EOF
chmod +x rex
fake() { printf '#!/bin/sh\necho "%s"\n' "$2" > "$1"; chmod +x "$1"; }
fake codex ''
rules() { jq -n --argjson commands "$1" '{resume_rules: ($commands | map({rule:{command:.}}))}' > rules; }
codex='["codex","resume",{"match":"uuid"}]'
rules "[$codex]"
"$cli" install >/dev/null
[[ ! -e "$root" && ! -e "$login" ]]
"$cli" doctor | grep 'native CLI' >/dev/null
mkdir -p .config/rex/bin
cp codex .config/rex/bin/
PATH="$HOME/.config/rex/bin:$PATH" reject 'custom Rex launcher' "$cli" install --no-daemon
rm .config/rex/bin/codex
"$cli" install --no-daemon --dry-run >/dev/null
[[ ! -e "$config" ]]
"$cli" install --no-daemon >/dev/null
"$cli" install >/dev/null
[[ ! -e "$login" && ! -e "$root/bin" && ! -e "$root/resume" ]]
[[ $(grep -c 'codex.flags.--no-daemon' "$config") == 1 ]]
reject 'rule missing' "$cli" doctor
jq '.resume_rules[0].rule.flags={"--no-daemon":"keep"}' rules > tmp && mv tmp rules
"$cli" doctor >/dev/null
remove_agents
reject 'customization' "$cli" install --no-daemon
rules '[]'
reject 'built-in' "$cli" install
fake agy ''
rules "[$codex]"
"$cli" install >/dev/null
[[ -f "$root/bin/agy" && ! -e "$root/bin/codex" ]]
remove_agents
"$cli" install --agents codex agy --no-daemon >/dev/null
grep 'codex.flags' "$config" >/dev/null
grep 'trust.agy' "$config" >/dev/null
remove_agents
print 'PASS: native, no-daemon and compatibility modes'

fake pi '1.6.2'
fake fx ''
pi='["pi","--session",{"match":"uuid"}]'
fx='["fx","--resume",{"match":"under","dir":"'"$HOME"'/.fx/sessions/v2"}]'
rules "[$pi,$fx,$codex]"
"$cli" install --agents codex pi fx >/dev/null
[[ ! -e "$root" && ! -e "$config" ]]
for version in 1.6.1 unknown; do
  fake pi "$version"
  reject 'newer' "$cli" install --agents pi agy
  [[ ! -e "$root" ]]
done
fake pi v1.10.0
rules '[["pi","--session",{"match":"id"}]]'
reject 'Pi rule' "$cli" install --agents pi
rules '[["fx","--resume",{"match":"under","dir":"/"}]]'
reject 'fx.lua' "$cli" install --agents fx
rules "[[\"$HOME/fx\",\"--resume\",{\"match\":\"under\",\"dir\":\"$HOME/.fx/sessions/v2\"}]]"
"$cli" install --agents fx >/dev/null
rm fx pi codex
fake opencode ''
fake claude ''
rules '[["agy",["--resume","--conversation","-r"],{"match":"uuid"}],["opencode",["--session","-s"],{"match":"id"}],["claude",["--resume","-r"],{"match":"uuid"}]]'
"$cli" doctor > summary
[[ $(grep -c 'compatible rule' summary) == 3 ]]
cp agy .config/rex/bin/agy
export PATH="$HOME/.config/rex/bin:$PATH"
"$cli" doctor --verbose | grep 'script launcher' >/dev/null
"$cli" doctor > summary
grep 'Custom launchers' summary >/dev/null
if grep -qE "private-fixture|$HOME|resume_rules|$(printf '\033')" summary; then fail 'diagnostic leak'; fi
REX_BLOCK=bogus reject 'Needs attention' "$cli" doctor
rm agy
reject 'command -v agy' "$cli" doctor
fake agy ''
rules '[["agy","--wrong",{"match":"uuid"}]]'
reject 'rule missing' "$cli" doctor
print '{"records":[{"program":"agy","trusted":true,"chosen":true,"command":["agy","private"]}]}' > rules
[[ $("$cli" status test) == 'Selected by Rex: agy' ]]
print '{"records":[{"program":"rex","rule":"agent_resume_dashboard","source":"detected","trusted":true,"chosen":true,"command":["rex","do","private"]}]}' > rules
[[ $("$cli" status test) == 'Selected by Rex: Agent Resume Dashboard' ]]
print '{"records":[{"program":"rex","rule":"private","trusted":true,"chosen":true}]}' > rules
[[ $("$cli" status test) == 'Selected by Rex: other program' ]]
print 'PASS: native checks, rule alternatives, launcher detection and redaction'

# The planner never prints a prompt or override, only a fixed mode or ID.
plan() {
  local expected=$1
  shift
  [[ $("$cli" __plan "$@") == "$expected" ]] || fail "unexpected route for $1"
}
override='shell_environment_policy.set.REX_BLOCK="block:fixture"'
plan no-daemon codex
plan no-daemon codex -c "$override"
plan no-daemon codex --config "$override" resume --last
plan no-daemon codex --config="$override" fork
plan no-daemon codex -c="$override" 'start a review'
plan no-daemon codex -c"$override"
plan watch codex -c "$override" --no-daemon -c 'model="example"'
plan watch codex --no-daemon --config 'value=with spaces=here'
plan '' codex -c
plan '' codex --config=
plan '' codex -c no-value
plan '' codex -c --remote=test
plan '' codex -c x=y exec 'say hello'
plan '' codex --config=x=y login
plan '' codex -c x=y --remote unix://
plan '' codex --no-daemon -c x=y --help
for cmd in exec mcp login; do plan '' codex --no-daemon "$cmd" hello; done
for arg in -i=hello --conversation=id --resume=id --prompt-interactive=hello -r=id; do
  plan watch agy "$arg"
done
plan '' agy --print hi
plan '' opencode run --session ses_abc
plan '' opencode --continue
sid=$("$cli" __plan opencode)
[[ "$sid" =~ '^ses_[a-zA-Z0-9]{26}$' && $sid != $("$cli" __plan opencode) ]]
plan "$sid" opencode --session "$sid"
plan "$sid" opencode -s "$sid"
plan "$sid" opencode --session="$sid"
print 'PASS: interactive routing, overrides, headless and remote commands'

# Check ANSI output via a real PTY. The fake Rex response has no rules.
unset OSC7577_TOKEN
export TERM=xterm-256color
script -q /dev/null "$cli" doctor > styled || :
grep -F $'\033[32m✓' styled >/dev/null
grep -F $'\033[31m✗' styled >/dev/null
NO_COLOR=1 script -q /dev/null "$cli" doctor > plain || :
grep -F '✓ Rex pane' plain >/dev/null
if grep -F $'\033[' plain >/dev/null; then fail 'unexpected color'; fi
print 'PASS: terminal colors and NO_COLOR'
