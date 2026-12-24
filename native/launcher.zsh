#!/bin/zsh -f
# Installed as bin/{codex,agy,opencode}. Keep the launch PID through exec.
app=${0:t}
bin=${0:A:h}
path=("${(@)path:#${bin}}")
helper="$bin/../resume"
if [[ -t 0 && -t 1 && ${REX_BLOCK-} == block:* && -n ${OSC7577_TOKEN-} &&
      -z ${TMUX-} && -z ${STY-} && -x "$helper" ]]; then
  mode=$("$helper" __plan "$app" "$@" 2>/dev/null) || mode=
  if [[ -n $mode ]] && "$helper" __watch "$app" "$mode" </dev/null 2>/dev/null; then
    case "$app:$mode" in
      codex:no-daemon) set -- --no-daemon "$@" ;;
      opencode:ses_*) (( $# )) || set -- --session "$mode" ;;
    esac
  fi
fi
exec "$app" "$@"
