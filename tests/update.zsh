# Isolated Git remotes. Each scenario has its own checkout and home.
[[ -n ${TMPDIR-} && ${TMPDIR} == "/private/tmp/rex tests."* && $HOME == "$TMPDIR/${1-}" && $PWD == "$HOME" ]] || exit 2
export GIT_AUTHOR_NAME=Test GIT_AUTHOR_EMAIL=test@example.invalid
export GIT_COMMITTER_NAME=Test GIT_COMMITTER_EMAIL=test@example.invalid
up="$HOME/upstream"
mkdir "$up"
cp "$cli" "$up/"
cp -R "$repo/lua" "$up/"
mkdir "$up/native"
cp "$repo"/native/*.{blood,c,zsh} "$repo/native/.gitignore" "$up/native/"
git -C "$up" init -q
commit_upstream() {
  git -C "$up" add .
  git -C "$up" commit -qm "$1"
}
commit_upstream initial
first=$(git -C "$up" rev-parse HEAD)
for f in "$up"/lua/{agent_resume,dashboard}.lua; do print -- '-- new version' >> "$f"; done
print '# new version' >> "$up/native/launcher.zsh"
sed -i '' 's/^set -eu$/set -eu; echo "new updater"/' "$up/rex-agent-resume"
commit_upstream newer
for scenario in upgrade checkout edits rollback dirty reload missing divergent; do
  (
    export HOME="$HOME/$scenario"
    mkdir -p "$HOME/.config/rex"
    cd "$HOME"
    export PATH="$HOME:/usr/bin:/bin:/usr/sbin"
    checkout="$HOME/working copy"
    git clone -q "$up" "$checkout"
    git -C "$checkout" switch -q -c old "$first"
    git -C "$checkout" branch --set-upstream-to=origin/main >/dev/null
    mkdir "$checkout/native/out"
    cp "$repo/native/out/rex-agent-resume" "$checkout/native/out/"
    tool="$checkout/rex-agent-resume"
    root="$HOME/.local/share/rex-agent-resume"
    module="$HOME/.config/rex/agent_resume.lua"
    dashboard="$HOME/.config/rex/agent_resume_dashboard.lua"
    cat > rex <<'EOF'
#!/bin/sh
echo "$*" >> "$HOME/calls"
test "$2" != "$FAIL"
EOF
    chmod 700 rex
    if [[ $scenario != checkout ]]; then
      cp "$checkout/lua/agent_resume.lua" "$module"
      cp "$checkout/lua/dashboard.lua" "$dashboard"
      cp "$dashboard" original
    fi
    case $scenario in
      upgrade)
        "$tool" install --agents agy codex --codex-mode compat >/dev/null
        "$tool" update > log
        grep 'new updater' log >/dev/null
        jq -e '.agents==["agy","codex"] and .codex_mode=="compat"' "$root/install.json" >/dev/null
        cmp "$root/bin/agy" "$up/native/launcher.zsh"
        cmp "$module" "$up/lua/agent_resume.lua"
        cmp "$dashboard" "$up/lua/dashboard.lua"
        [[ $(<calls) == $'config check\nconfig reload' ]]
        "$tool" update --local | grep 'up to date' >/dev/null ;;
      checkout)
        "$tool" update | grep 'Checkout only' >/dev/null
        [[ ! -e "$root" && ! -e "$module" && ! -e "$dashboard" && ! -e calls && ! -e .zlogin ]] ;;
      edits)
        cp "$module" old
        print -- '-- custom' > "$dashboard"
        reject 'edited Lua' "$tool" update
        cmp old "$module"
        [[ $(<"$dashboard") == '-- custom' && ! -e calls ]] ;;
      rollback)
        "$tool" install --agents agy >/dev/null
        cp -R "$root" before
        cp "$module" old
        FAIL=check reject 'config' "$tool" update
        cmp "$module" old
        cmp "$dashboard" original
        diff -r before "$root"
        [[ $(<calls) == 'config check' ]]
        "$tool" update --local >/dev/null
        cmp "$dashboard" "$up/lua/dashboard.lua" ;;
      dirty)
        print '# local edit' >> "$checkout/native/launcher.zsh"
        reject 'stash' "$tool" update
        [[ $(git -C "$checkout" rev-parse HEAD) == "$first" && ! -e calls ]] ;;
      reload)
        FAIL=reload reject 'rex config reload' "$tool" update
        cmp "$dashboard" "$up/lua/dashboard.lua"
        [[ ! -e "$root" ]] ;;
      missing)
        "$tool" install --agents agy >/dev/null
        print '# removed' > .zlogin
        reject 'Missing managed section' "$tool" update --local
        [[ $(<.zlogin) == '# removed' && ! -e calls ]] ;;
      divergent)
        git -C "$checkout" commit -q --allow-empty -m local
        reject 'git pull failed' "$tool" update
        cmp original "$dashboard"
        [[ ! -e calls ]] ;;
    esac
    print "PASS: update / $scenario"
  )
done
