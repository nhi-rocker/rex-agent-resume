#!/bin/zsh -f
# Run the native suite in disposable homes, with no real agents or server.
set -eu
setopt pipefail
cd "${0:A:h:h}"
(cd native && blood check && blood lint && blood test --release)
./rex-agent-resume --help >/dev/null
tests/lua.zsh
tmp=$(mktemp -d "/private/tmp/rex tests.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
cc -Wall -Wextra -Werror tests/terminal.c native/platform.c -lsqlite3 -lresolv -o "$tmp/pty-test"
for suite in cli update terminal; do
  mkdir "$tmp/$suite"
  env -i PATH=/usr/bin:/bin:/usr/sbin HOME="$tmp/$suite" TMPDIR="$tmp" \
    /bin/zsh -f tests/sandbox.zsh "$suite"
done
