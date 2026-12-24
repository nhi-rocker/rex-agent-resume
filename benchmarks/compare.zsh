#!/bin/zsh -f
set -eu
cd "${0:A:h:h}"
./rex-agent-resume --help >/dev/null
tmp=$(mktemp -d /private/tmp/rex-bench-XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/presence"
cc -Wall -Wextra -Werror -O2 benchmarks/compare.c -o "$tmp/compare"
env -i HOME="$tmp" PATH=/usr/bin:/bin "$tmp/compare" "$PWD/native/out/rex-agent-resume" "$tmp/presence"
