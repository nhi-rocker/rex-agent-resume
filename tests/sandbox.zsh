#!/bin/zsh -f
set -eu
setopt pipefail
umask 077
[[ "$HOME" == "/private/tmp/rex tests."*"/$1" && "$HOME" == "$TMPDIR/$1" ]] || exit 2
repo=${0:A:h:h}
cli="$repo/rex-agent-resume"
root="$HOME/.local/share/rex-agent-resume"
config="$HOME/.config/rex/init.lua"
login="$HOME/.zlogin"
manifest="$root/install.json"
export PATH="$HOME:$PATH"
cd "$HOME"
fail() { print -u2 -- "FAIL: $*"; exit 1; }
reject() {
  local expected=$1
  shift
  local out
  if out=$("$@" 2>&1); then fail "expected failure: $*"; fi
  [[ "$out" == *"$expected"* ]] || fail "expected $expected, got: $out"
}
case "$1" in
  cli|update) source "$repo/tests/$1.zsh" ;;
  terminal)
    "$cli" install --agents codex agy opencode --codex-mode compat >/dev/null
    "$TMPDIR/pty-test" "$root/bin"
    ;;
  *) exit 2 ;;
esac
if [[ $1 == terminal ]]; then
  for app in agy codex opencode; do
    rm "$HOME/$app"
    printf '#!/bin/sh\nprintf "%%s\\n" "$@"\n' > "$HOME/$app"
    chmod +x "$HOME/$app"
    REX_BLOCK=block:test OSC7577_TOKEN=fixture "$root/bin/$app" 'a quoted prompt' '$(echo hello)' -- > result
    printf '%s\n' 'a quoted prompt' '$(echo hello)' -- | cmp - result
  done
  ln -s "$HOME/loop" "$HOME/loop"
  printf '#!/bin/sh\necho "argcount=$#"\n' > "$HOME/codex"
  for var in TMUX STY; do
    env "$var=nested" PATH="$root/bin:$HOME/loop:$PATH" REX_BLOCK=block:test OSC7577_TOKEN=fixture \
      /usr/bin/script -q /dev/null "$root/bin/codex" > result
    grep -F 'argcount=0' result >/dev/null
  done
  print 'PASS: redirects and nested terminal pass-through'
fi
