"""Golden configuration and rules from the original Python installer, for parity tests."""

import os
from pathlib import Path

APPS = ("codex", "agy", "opencode")
NATIVE = ("fx", "pi")
CODEX_COMMAND = ["codex", "resume", {"match": "uuid"}]
DAEMON_RULE = 'rex.set("resume.trust.codex.flags.--no-daemon", "keep")'
CODEX_MODES = ("native", "no-daemon", "compat")
SHELL = """if [[ ${REX_BLOCK-} == block:* ]]; then
  path=("$HOME/.local/share/rex-agent-resume/bin" "${(@)path:#$HOME/.local/share/rex-agent-resume/bin}")
fi"""
RULE = 'rex.set("resume.trust.agy", { command = { "agy", "--conversation", rex.match.uuid } })'


def paths():
    home = Path.home()
    root = home / ".local/share/rex-agent-resume"
    login = Path(os.getenv("ZDOTDIR") or home) / ".zlogin"
    config = Path(
        os.getenv("REX_CONFIG")
        or Path(os.getenv("XDG_CONFIG_HOME") or home / ".config") / "rex/init.lua"
    )
    if not all(p.is_absolute() for p in (login, config)):
        raise ValueError("Use absolute paths for shell and Rex configuration")
    return root, login, config


def accepts_command(rule, expected):
    """Rex can list alternatives for literal words. Keep matchers exact."""
    if not isinstance(rule, list) or len(rule) != len(expected):
        return False
    return all(
        actual == word
        or (isinstance(word, str) and isinstance(actual, list) and word in actual)
        for actual, word in zip(rule, expected)
    )
