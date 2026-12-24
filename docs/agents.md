# Agent setup

[Dashboard](../README.md) · [Verify and troubleshoot](troubleshooting.md) · [Update or uninstall](#update-or-uninstall)

Run these commands from the repository root. If your agent is already **Ready**, you can skip installation.

## Supported agents

Some agents report conversations to Rex natively. Others use a local launcher installed by this tool.

| Agent | Integration | How it works | Verification status |
| --- | --- | --- | --- |
| **Codex** | Native (default) · [2 opt-in modes](#codex-modes) | Uses [Codex’s native reporting](https://github.com/openai/codex/pull/66383). No wrapper needed by default. | Codex 0.179.0 emitted the right thread ID in isolated `--no-daemon` tests. |
| **Antigravity CLI (`agy`)** | Managed launcher | Watches the conversation `.lock` file held by the running CLI. | With the original local launcher, Rex selected a trusted record after an existing conversation was resumed. |
| **OpenCode 2** | Experimental launcher (opt-in) | Waits for the requested session ID to be created or viewed in the current project. | With the original local launcher, Rex recorded the correct session ID and working directory for a resumed conversation. |
| **fx** | Native (checked only) | Checks fx’s own `--resume` rule scoped to `~/.fx/sessions/v2`. | Rule verified with fx 0.0.20. |
| **Pi** | Native (checked only) | Checks Pi’s version (`> 1.6.1`) and Rex’s `pi --session <uuid>` rule. | Verified with Pi 1.11.0; Rex recorded the saved session ID. |
| **Claude Code** | Built into Rex | Use Rex’s own hook. No wrapper installed. | Handled by Rex. |

> [!NOTE]
> The Blood port passed terminal tests with stand-ins for all three agents and a saved-chat check with the real Codex CLI. Live tests verified agy conversation switching and OpenCode registration. An isolated Rex server restored a stand-in agent after restart. A full reboot with all three real agents remains unverified.

## Optional launcher setup

The dashboard and watcher work on their own. To add managed launchers or check native integrations, run the following from the checkout on Apple Silicon macOS 15+ with zsh, Blood 0.0.22, and Xcode Command Line Tools. [Build the native CLI](../native/README.md) before use.

Preview changes with `./rex-agent-resume install --dry-run`.

### 1. Install or check your agents

- **Default install** (checks Codex’s native rule and installs a launcher for `agy` if present):
  ```sh
  ./rex-agent-resume install &&
  rex config check &&
  rex config reload
  ```
- **Using Codex, `fx`, or `pi` only?** No wrapper is needed. Run a read-only check instead (omit any agent you do not use)—it fails if the CLI or Rex rule is missing and writes no files:
  ```sh
  ./rex-agent-resume install --agents codex fx pi
  ```
- **Want OpenCode 2 or another Codex mode?** See [Agent-specific options](#agent-specific-options) before installing.

### 2. Check in a new Rex tab

If installation added wrappers or a Rex rule, **open a new Rex tab** so your login shell picks up the updated `PATH`, then run:

```sh
cd ~/rex-agent-resume
./rex-agent-resume doctor
```

Start your agent as usual. Only new launches are tracked.

[Verify the new pane](troubleshooting.md#verify-before-restarting) before relying on recovery.

## Agent-specific options

### Codex modes

Start with plain `codex` in a new Rex pane, save a conversation with `/rename resume-test`, and [check the live record](troubleshooting.md#verify-before-restarting) from another pane. If Rex selected the right conversation, you are done.

| Mode | Install command | Launch command | What it changes |
| --- | --- | --- | --- |
| **Native** (default) | `./rex-agent-resume install --agents codex` | `codex` | Checks the CLI and Rex rule. Writes nothing. |
| **Native (`--no-daemon`)** | `./rex-agent-resume install --no-daemon` | `codex --no-daemon` | Adds `rex.set("resume.trust.codex.flags.--no-daemon", "keep")` to Rex and records it for uninstall. Leaves the CLI untouched. |
| **Compatibility** | `./rex-agent-resume install --codex-mode compat` | `codex` | Installs a launcher that adds `--no-daemon` and monitors the open rollout file. |

- **When to use `--no-daemon`:** Useful when separate agent processes need their own pane environment. Plain `codex` keeps its normal settings.
- **When to use `compat`:** Only if native reporting is unavailable. It reports a minimal resume command and cannot replay arbitrary launch settings.
- **Using config overrides:** In compatibility mode, you can launch with leading `-c key=value` or `--config key=value` options, including repeated overrides. For example, `codex -c check_for_update_on_startup=false`. The launcher forwards the original arguments to Codex. **Rex resumes the conversation with the normal configuration.** The helper sends only `codex resume <thread-id>`. If your overrides affect permissions, project access or model choice, check those settings before continuing after a restart.
- **Combining agents:** Passing `--no-daemon` or `--codex-mode` without `--agents` selects only `codex` (disabling automatic `agy` detection). To include other agents, pass the full selection, for example:
  ```sh
  ./rex-agent-resume install --agents codex agy --codex-mode no-daemon
  ```
  After either opt-in install, run `rex config check && rex config reload` and open a new tab.
- **`REX_BLOCK` and `shell_environment_policy`:** Pane identity and resume are separate. A project with `shell_environment_policy.inherit = "core"` can strip `REX_BLOCK` from shell commands while Codex still reports the right conversation. Passing a `-c` override to restore `REX_BLOCK` suppressed native reporting in our tests. This tool does not change your shell environment policy.
- **Upgrading from an earlier release:** Reinstalling preserves an existing Codex wrapper as compatibility mode. To switch modes, uninstall first, then reinstall. The installer never removes hand-written launchers.

### OpenCode 2 (experimental, opt-in)

OpenCode is opt-in because passing `--session` changes how a bare launch behaves (it can create an empty session). To include it, select your agents explicitly instead of running bare `install`:

```sh
./rex-agent-resume install --agents codex agy opencode &&
rex config check &&
rex config reload
```

List only the agents you use, then open a new Rex tab so `~/.zlogin` updates `PATH`.

- **Version requirement:** Requires OpenCode 2 with support for creating a session from a supplied ID.
- **How detection works:** The monitor reads the local OpenCode 2 SQLite store in read-only mode (`OPENCODE_DB` if set, otherwise `$XDG_DATA_HOME/opencode/opencode.db`, defaulting to `~/.local/share/opencode/opencode.db`).
- **Caveats:**
  - A matching root session must be created or viewed since launch. If the schema differs or OpenCode does not record the view, no report is sent.
  - Detection cannot prove which pane viewed an existing session shared by multiple processes.
  - Switching conversations inside OpenCode keeps the launch conversation ID. Relaunch with the desired ID before relying on restore.

### Native `fx` and `pi`

Use `fx` and `pi` directly in Rex—no launcher is needed. `doctor` detects them automatically. To verify them explicitly without changing any files (omit any agent you do not use):

```sh
./rex-agent-resume install --agents fx pi
```

You can also include `fx` and `pi` alongside managed agents; if a requested native check fails, installation stops before writing anything. Native CLIs should resolve to their normal executables.

- **fx:** Manages its own `fx.lua`. The check looks for the bare command or installed executable path with a rule limited to `~/.fx/sessions/v2`. If missing, check fx’s `rex_resume_rule` setting and confirm Rex loads the rule.
- **Pi:** Requires Pi [newer than 1.6.1](https://www.superlogical.com/rex/docs/features/session-restore). The check runs `pi --version` and verifies the UUID rule in Rex’s configuration.

## How it works and what it changes

### Files modified

Native-only checks (`codex` default, `fx`, `pi`) write no files. When installing wrappers or Codex `--no-daemon` mode, `install` writes:
- `~/.local/share/rex-agent-resume/` — an `install.json` manifest (recording installed block text and file hashes for clean upgrades and uninstalls), plus a native `resume` executable and short zsh launchers under `bin/` for wrapped agents.
- `~/.zlogin` — a marked block that prepends the launcher directory to `PATH` only inside Rex panes (for wrapped agents).
- `~/.config/rex/init.lua` — a UUID-only resume rule for `agy` and/or a `--no-daemon` keep rule when using Codex `--no-daemon` mode.

The installer respects `ZDOTDIR`, `XDG_CONFIG_HOME`, and `REX_CONFIG`, and refuses to overwrite conflicting rules, locally edited managed blocks, or symlinked target files. Review any existing custom wrappers before installing.

### Runtime behavior

- When a wrapped agent launches, a Blood helper forks once and runs detached (so the agent owns no child process) and uses macOS `kqueue` to watch the agent PID for exit.
- For Codex compatibility mode and `agy`, the helper checks only the local agent PID once per second through macOS `libproc` until the agent exits. For OpenCode, it checks the SQLite database, sends at most one report, and exits immediately afterward.
- The helper writes an [OSC 7577](https://www.superlogical.com/rex/docs/build/program-resume) report to the pane; Rex stores the resume record.
- Nothing writes conversation history, stores the terminal token, or sends telemetry.

## Scope and limitations

- **Direct Rex panes only:** Launchers skip tracking inside `tmux` and GNU Screen.
- **New interactive launches only:** Already-running panes are untouched, and old commands are not replayed at login.
- **PID ownership:** Codex compatibility and `agy` discovery follow the launch PID. Symlinks and `exec` shims work when the resulting process holds the session file; wrappers that spawn a separate process to hold that file are unsupported (`doctor --verbose` warns on script launchers—prefer a direct executable).
- **Supported command forms:**
  - **Codex (`compat`):** Bare launches, a single multiword prompt, `resume`, and `fork`, optionally preceded by `-c` or `--config` overrides (injects `--no-daemon`; CLIs without that flag need an upgrade or removal of this integration).
  - **agy:** Bare launches, `-c` / `--continue`, or a single option from `-i`, `--prompt-interactive`, `-r`, `--resume`, or `--conversation` (including `--flag=value` forms). The presence directory must be in its default location.
  - **OpenCode:** Bare launches and a standalone `-s ID`, `--session ID`, or `--session=ID`. Does not infer an ID from the last conversation used in a directory.
  - **All other forms pass through untouched and untracked** (no resume helper is started)—for example, combining flags or passing extra model/permission flags to wrapped `agy` or `opencode`, or passing other leading flags or a single-word prompt to Codex `compat`.
- **Minimal resume commands:** When a wrapped launch is tracked, the reported resume command contains only the program, resume flag, and session ID. Original prompts and trailing arguments (such as extra flags after `codex resume` or `codex fork`) are not replayed.
- **Ambiguous detection:** Two completed scans without a unique Codex or agy conversation clear a prior report. A failed inspection can leave the previous report in place. Confirm the ID after switching sessions.

## Update or uninstall

Run this on each machine where you use Rex, from a checkout you trust.

```sh
cd ~/rex-agent-resume
./rex-agent-resume update
```

The updater runs `git pull --ff-only` on the current branch and uses the updated installer. It preserves your managed agents and Codex mode, refreshes existing Lua copies, and checks and reloads Rex when its configuration or Lua tools are installed. A dashboard-only checkout stays dashboard-only. Reopen running dashboards to load the updated script. Running agents are left alone.

**Upgrading from v0.1.0 or v0.1.1?** Install [Blood 0.0.22](../native/README.md#build) and Xcode Command Line Tools first. Run the following once instead of starting the old updater, which expects a retired entrypoint. This also finishes the upgrade if that updater has already pulled the new code.

```sh
git pull --ff-only && ./rex-agent-resume update --local
```

Dashboard-only users can simply pull the repository and restart the Lua script. For later upgrades, use `./rex-agent-resume update`. Use `--local` to skip the network step.

Commit or stash tracked edits before updating. The updater refuses modified launchers and unrecognized Lua copies. If you use a shallow clone, fetch the older history before retrying. A failed Rex configuration check rolls back installed files, leaving the checkout updated. If only the reload failed, run `rex config reload` in Rex.

To change your agent selection or Codex mode, uninstall first.

```sh
./rex-agent-resume uninstall --dry-run
./rex-agent-resume uninstall
rex config check
rex config reload
```

Open a new login shell afterward. Uninstall preserves unrelated configuration and agent histories. If a managed file was edited locally, review the diff before reverting your edits.
