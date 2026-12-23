# rex-agent-resume

Return to the right coding conversation in each [Rex](https://www.superlogical.com/rex/docs/features/session-restore) pane after a server restart. Even if three panes share a working directory, Rex can associate each pane with a different conversation.

**Preview · macOS · zsh · Python 3.9+**. No package manager, account, or network service required by the integration.

## Quickstart

In a Rex tab on macOS, run these commands from a zsh login shell. The default install checks Codex’s native resume rule and installs a launcher for Antigravity CLI (`agy`) if present. **Codex alone needs no wrapper.** For experimental OpenCode 2 support, [select agents explicitly](#installation-options) before installing.

```sh
git clone https://github.com/nhi-rocker/rex-agent-resume.git ~/rex-agent-resume &&
cd ~/rex-agent-resume &&
./rex-agent-resume install &&
rex config check &&
rex config reload
```

**Open a new Rex tab** and check the setup.

```sh
cd ~/rex-agent-resume
./rex-agent-resume doctor
```

Start `codex` or `agy` as usual. If you only use Codex, you can skip installation and go straight to verification. Only new launches are tracked. [Verify a live conversation](#verify-before-restarting) before your first restart.

## Supported agents

| Agent | How recovery works | Evidence |
| --- | --- | --- |
| Codex | Uses [Codex’s native reporting](https://github.com/openai/codex/pull/66383) by default. [Two opt-in modes](#codex-modes) cover other setups. | Codex 0.179.0 emitted the correct thread ID in isolated `--no-daemon` tests. |
| Antigravity CLI (`agy`) | Reads the name of the conversation lock held by the running CLI. | Rex accepted a live record from the original launcher. |
| OpenCode 2 | Waits for the requested ID to be created or viewed in the current project. | Experimental, opt-in. Tested with a stand-in process only. |
| fx | Native. Checks fx’s own `--resume` rule scoped to its session directory. | Rule verified with fx 0.0.20. |
| Pi | Native. Checks Pi’s version and Rex’s `pi --session <uuid>` rule. | Verified with Pi 1.11.0. Rex recorded the same session ID that Pi saved. |
| Claude Code | Use Rex’s own hook. | No wrapper installed. |

This repository packages those launchers for a clean installation. The packaged version has terminal integration tests. A full reboot with the packaged version still needs verification.

## Codex modes

Start with plain `codex` in a new Rex pane. Run `/rename resume-test` in a fresh conversation to save it without sending a prompt. [Check the live record](#verify-before-restarting) from another pane. If Rex selected the right conversation, you’re done.

| Mode | Install command | Launch command | Changes |
| --- | --- | --- | --- |
| Native (default) | `./rex-agent-resume install --agents codex` | `codex` | Checks the CLI and Rex rule. Writes nothing. |
| Native without the daemon | `./rex-agent-resume install --no-daemon` | `codex --no-daemon` | Adds a Rex rule to keep the flag and records it for uninstall. Leaves the CLI untouched. |
| Compatibility | `./rex-agent-resume install --codex-mode compat` | `codex` | Installs a launcher that adds `--no-daemon` and monitors the open rollout file. |

The second mode is useful when separate agent processes need their own pane environment. It adds `rex.set("resume.trust.codex.flags.--no-daemon", "keep")` to Rex. Plain `codex` still uses its usual settings. Use the compatibility launcher only if native reporting is unavailable. It reports a minimal resume command and cannot recreate arbitrary launch settings.

After either opt-in install, run `rex config check && rex config reload` and open a new tab. To include other agents, pass the full selection, for example `./rex-agent-resume install --agents codex agy --codex-mode no-daemon`.

**Pane identity and resume are separate.** A project with `shell_environment_policy.inherit = "core"` can filter `REX_BLOCK` from shell commands while Codex still reports the correct conversation. Passing a `-c` override to restore that variable suppressed native reporting in our tests. This project does not change your shell environment policy.

**Upgrading from an earlier release?** Reinstalling preserves an existing Codex wrapper as compatibility mode. To switch modes, uninstall first, then reinstall with your desired selection. The installer does not remove hand-written launchers.

## Native fx and Pi support

Use `fx` and `pi` directly in Rex. No launcher is needed. `doctor` detects installed native agents. To check both explicitly, run the following from the checkout, omitting any agent you do not use.

```sh
./rex-agent-resume install --agents fx pi
```

This checks the CLIs and Rex configuration without changing files. You can also include these names alongside managed agents. If a requested native check fails, installation stops before writing anything.

- **fx** manages its own `fx.lua`. The check recognizes the bare command or installed executable path with a rule limited to `~/.fx/sessions/v2`. If missing, check fx’s `rex_resume_rule` setting and confirm Rex loads the rule.
- **Pi** must be [newer than 1.6.1](https://www.superlogical.com/rex/docs/features/session-restore). The check runs `pi --version` and looks for the UUID rule in Rex’s configuration.

A configured rule alone cannot confirm that a running program has reported its conversation. [Check a live pane](#verify-before-restarting) to verify that step. Native CLIs should resolve to their normal executables.

## Installation options

Use a Mac with Rex, a zsh login shell, `/usr/bin/python3`, and `/usr/sbin/lsof`. Apple’s Command Line Tools supply Python and the compiler used by the tests. To preview changes before installing, run these commands from the checkout.

```sh
./rex-agent-resume doctor
./rex-agent-resume install --dry-run
```

Run `doctor` from a Rex login shell. The summary checks each installed launcher and its expected resume command against Rex’s configured rules. Set `NO_COLOR=1` to keep checkmarks without color. Redirected output uses plain text. Use `doctor --verbose` for executable paths, script launcher warnings, and the full Rex configuration report. It exits nonzero outside a direct Rex pane, if the token or required tools are missing, if an installed launcher or underlying executable is unavailable, or if the expected rule is missing, customized beyond recognition, or unreadable.

To include OpenCode 2, replace `./rex-agent-resume install` in the quickstart with the command below. List only the agents you use.

```sh
./rex-agent-resume install --agents codex agy opencode
```

OpenCode is opt-in because passing `--session` changes how a bare launch starts. It can create an empty session. Use OpenCode 2 with support for creating a session from a supplied ID. The monitor checks the local OpenCode 2 SQLite store in read-only mode. It uses `OPENCODE_DB` when set, otherwise `$XDG_DATA_HOME/opencode/opencode.db` (default `~/.local/share/opencode/opencode.db`). A matching root session must be created or viewed since launch. If the schema differs or the CLI does not record the view, no report is sent. This check cannot prove which pane viewed an existing session shared by multiple processes. If you switch conversations inside OpenCode, the saved ID still refers to the launch conversation. Relaunch with the desired ID before relying on restore.

## Verify before restarting

1. In the new tab, run `echo "$REX_BLOCK"` and save the block ID. Check `command -v codex` or your chosen agent. For native Codex it should resolve to your usual executable. For wrapped agents it should resolve to the installed launcher. Shell aliases and functions may take precedence.
2. Start the agent normally. Save a conversation (use `/rename` in Codex). Leave it open.
3. From a second tab, run the following with that block ID.

```sh
cd ~/rex-agent-resume
./rex-agent-resume status 'block:REPLACE_ME'
```

A successful status means Rex selected a trusted record. If needed, inspect `rex block call -b 'block:REPLACE_ME' program_resume_records` locally to compare the command and ID. This output can include private arguments. Do not post it publicly.

A record is not a guarantee of successful recovery. Keep the original project directory and CLI installation available. Exiting the agent normally clears the record. Quitting the Mac app can leave the Rex server running.

## Scope and limits

- Launch directly in Rex. The launchers skip tracking under tmux and GNU Screen.
- Codex compatibility and agy discovery follow the launch PID. Symlinks and shims that use `exec` work when the resulting process holds the session file. A launcher that spawns another process to hold that file is unsupported. `doctor --verbose` warns about script launchers. Use a direct executable when available.
- Only new interactive launches in Rex are eligible. Already running panes are left alone. There is no login-time replay of old commands.
- The Codex compatibility launcher uses `--no-daemon` so the pane owns its rollout. Bare launches, multiword prompts, `resume`, and `fork` are supported. A CLI without that flag needs an upgrade or removal of this integration.
- agy supports bare launches, `-i`, `--prompt-interactive`, `--continue`, and explicit conversation arguments, including `--conversation=ID` and `--prompt-interactive=TEXT`. The presence directory must be in its default location.
- OpenCode supports bare launches and an explicit `-s ID`, `--session ID`, or `--session=ID`. It does not infer an ID from the last conversation used in a directory.
- Other command forms pass through. Wrapper-generated resume commands contain only the program, resume flag and ID. Launch prompts, model overrides, permission flags, and other original arguments are not replayed.
- If detection is ambiguous, the monitor sends no new report. A previous record may remain selected. Confirm the ID after switching sessions.

## What changes

For wrapped agents, the installer copies a Python runtime and short launchers into `~/.local/share/rex-agent-resume/`. It appends a marked block to `.zlogin` that prepends the launcher directory only in Rex. For agy it adds a UUID-only rule to Rex’s `init.lua`. It respects `ZDOTDIR`, `XDG_CONFIG_HOME` and `REX_CONFIG`. It records the installed block text and file hashes for upgrades. It refuses conflicting rules, edited managed blocks and symlinked target files. Existing wrappers should be reviewed before installing.

A detached helper uses macOS kqueue to watch for process exit. It polls only the local agent PID with `lsof` for Codex compatibility mode and agy. OpenCode sends at most one report after the database check. The helper writes [OSC 7577](https://www.superlogical.com/rex/docs/build/program-resume) to the pane and exits when its parent exits. Rex stores the resume record. The integration does not write conversation history, store the terminal token, or send telemetry.

## Remove or update

```sh
./rex-agent-resume uninstall --dry-run
./rex-agent-resume uninstall
rex config check
rex config reload
```

Open a new login shell afterward. Re-run `install` from an updated checkout to refresh the same agents. To change the selection, uninstall first. If a managed file was edited, review the difference before undoing your edits. Uninstall preserves unrelated configuration and agent histories.

See [CONTRIBUTING.md](CONTRIBUTING.md) for local tests and the manual release checklist.
