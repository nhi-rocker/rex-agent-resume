# rex-agent-resume

**Which coding agents will come back after a restart?** See which panes have a trusted resume record in [Rex](https://www.superlogical.com/rex/docs/features/session-restore) and which need attention before you reboot.

![Demo dashboard showing five ready panes, one untrusted OpenCode report and one unregistered agy pane](docs/dashboard.svg)

## Try the live dashboard

Run this in a dedicated Rex tab. The dashboard uses Rex’s built-in Lua runtime. It needs no installation, Python, or config changes.

```sh
git clone https://github.com/nhi-rocker/rex-agent-resume.git ~/rex-agent-resume &&
cd ~/rex-agent-resume &&
rex do ./lua/dashboard.lua --all
```

The dashboard updates as agents start, register conversations, and exit. Press **Ctrl-C** to stop. Each fraction is **ready / recognized** for that agent. Panes that need attention appear first. The dashboard suggests one next step per agent and issue.

| Status | What to do |
| --- | --- |
| **Ready** | Rex selected a trusted report. [Verify the conversation](#verify-before-restarting) if you switched chats. |
| **Unregistered** | Save a conversation, then check whether the agent needs [a launcher](#supported-agents). |
| **Untrusted** | Run `rex config check` and review the rule for that program. |
| **Pending** | Rex has a trusted report but hasn’t selected it. Check the pane again after startup. |

The dashboard reads records without changing them. It can’t guarantee recovery. Shells and unidentified processes are counted separately. Use `rex do ./lua/dashboard.lua --all audit=true` to see them, or `rex do ./lua/dashboard.lua demo=true` to show the sample above.

Prefer the command palette? [Set up **Agent Resume Dashboard**](lua/README.md#command-palette) to open it once per session. Choose it again to focus the same tab.

## Build your own watcher

[watch.lua](lua/watch.lua) is a small example that listens for resume events and prints the pane ID, reason, and selection state. Start it in a separate tab from the checkout, then save and quit a conversation in another pane.

```sh
rex do ./lua/watch.lua --all --for 5m
```

[Explore the Lua tools](lua/README.md) for the command-palette action, detection rules, and watcher customization.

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
> The live agy and OpenCode checks used the original local launchers. The packaged launchers passed terminal tests with stand-in processes. Live registration with the packaged launchers and recovery after a full reboot remain unverified.

## Optional launcher setup

The dashboard and watcher work on their own. To add managed launchers or check native integrations, run the following from the checkout on macOS with a zsh login shell, `/usr/bin/python3` (3.9+), and `/usr/sbin/lsof`.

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

## Verify before restarting

Confirm Rex recorded a live conversation before relying on restore after a restart:

1. In a new Rex tab, grab the pane’s block ID and confirm which binary resolves:
   ```sh
   echo "$REX_BLOCK"
   command -v codex   # or agy, opencode, fx, pi
   ```
   Native agents should resolve to their normal executable; wrapped agents should resolve to `~/.local/share/rex-agent-resume/bin/<agent>`. Shell aliases and functions can take precedence.
2. Start the agent normally, save a conversation (in Codex, run `/rename resume-test` to save without sending a prompt), and leave it open.
3. From a **second tab**, check what Rex selected for that pane:
   ```sh
   cd ~/rex-agent-resume
   ./rex-agent-resume status 'block:REPLACE_ME'
   ```

A passing status means Rex selected a trusted resume record. To inspect the exact recorded command and ID locally, run:

```sh
rex block call -b 'block:REPLACE_ME' program_resume_records
```

> [!WARNING]
> `program_resume_records` output can contain private command arguments. Do not post it publicly.

**Keep in mind:**
- A configured Rex rule alone does not prove a running program reported its conversation—always check a live pane.
- A saved record is not a guarantee of recovery. Keep the original project directory and CLI installation intact.
- Exiting an agent normally clears its record. Quitting the Rex Mac app can leave the Rex server running.

## Agent-specific options

### Codex modes

Start with plain `codex` in a new Rex pane, save a conversation with `/rename resume-test`, and [check the live record](#verify-before-restarting) from another pane. If Rex selected the right conversation, you are done.

| Mode | Install command | Launch command | What it changes |
| --- | --- | --- | --- |
| **Native** (default) | `./rex-agent-resume install --agents codex` | `codex` | Checks the CLI and Rex rule. Writes nothing. |
| **Native (`--no-daemon`)** | `./rex-agent-resume install --no-daemon` | `codex --no-daemon` | Adds `rex.set("resume.trust.codex.flags.--no-daemon", "keep")` to Rex and records it for uninstall. Leaves the CLI untouched. |
| **Compatibility** | `./rex-agent-resume install --codex-mode compat` | `codex` | Installs a launcher that adds `--no-daemon` and monitors the open rollout file. |

- **When to use `--no-daemon`:** Useful when separate agent processes need their own pane environment. Plain `codex` keeps its normal settings.
- **When to use `compat`:** Only if native reporting is unavailable. It reports a minimal resume command and cannot replay arbitrary launch settings.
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

## Diagnostics (`doctor`)

Run `./rex-agent-resume doctor` from a Rex login shell to check installed launchers, underlying executables, and expected Rex trust rules.

- `./rex-agent-resume doctor --verbose` — shows resolved executable paths, script launcher warnings, and the full `rex config check` report.
- `NO_COLOR=1` — keeps status checkmarks without ANSI colors. Piped or redirected output uses plain text automatically.
- **Pre-install native detection:** Before anything is installed, `doctor` only checks native CLIs already visible on `PATH` (and skips `fx` unless `~/.fx` or an `fx --resume` rule already exists). Use `./rex-agent-resume install --agents <agent>` for a strict read-only check.
- **Exit status:** Exits nonzero if run outside a direct Rex pane, if the OSC 7577 token or required tools are missing, if an installed launcher or its underlying executable is unavailable, if a managed file is missing or locally modified, or if an expected rule is missing, unreadable, or customized beyond recognition.

## How it works and what it changes

### Files modified

Native-only checks (`codex` default, `fx`, `pi`) write no files. When installing wrappers or Codex `--no-daemon` mode, `install` writes:
- `~/.local/share/rex-agent-resume/` — an `install.json` manifest (recording installed block text and file hashes for clean upgrades and uninstalls), plus `runtime.py` and short launchers under `bin/` for wrapped agents.
- `~/.zlogin` — a marked block that prepends the launcher directory to `PATH` only inside Rex panes (for wrapped agents).
- `~/.config/rex/init.lua` — a UUID-only resume rule for `agy` and/or a `--no-daemon` keep rule when using Codex `--no-daemon` mode.

The installer respects `ZDOTDIR`, `XDG_CONFIG_HOME`, and `REX_CONFIG`, and refuses to overwrite conflicting rules, locally edited managed blocks, or symlinked target files. Review any existing custom wrappers before installing.

### Runtime behavior

- When a wrapped agent launches, a double-forked helper runs detached (so the agent owns no child process) and uses macOS `kqueue` to watch the agent PID for exit.
- For Codex compatibility mode and `agy`, the helper polls only the local agent PID with `lsof` until the agent exits. For OpenCode, it checks the SQLite database, sends at most one report, and exits immediately afterward.
- The helper writes an [OSC 7577](https://www.superlogical.com/rex/docs/build/program-resume) report to the pane; Rex stores the resume record.
- Nothing writes conversation history, stores the terminal token, or sends telemetry.

## Scope and limitations

- **Direct Rex panes only:** Launchers skip tracking inside `tmux` and GNU Screen.
- **New interactive launches only:** Already-running panes are untouched, and old commands are not replayed at login.
- **PID ownership:** Codex compatibility and `agy` discovery follow the launch PID. Symlinks and `exec` shims work when the resulting process holds the session file; wrappers that spawn a separate process to hold that file are unsupported (`doctor --verbose` warns on script launchers—prefer a direct executable).
- **Supported command forms:**
  - **Codex (`compat`):** Bare launches, a single multiword prompt, `resume`, and `fork` (injects `--no-daemon`; CLIs without that flag need an upgrade or removal of this integration).
  - **agy:** Bare launches, `-c` / `--continue`, or a single option from `-i`, `--prompt-interactive`, `-r`, `--resume`, or `--conversation` (including `--flag=value` forms). The presence directory must be in its default location.
  - **OpenCode:** Bare launches and a standalone `-s ID`, `--session ID`, or `--session=ID`. Does not infer an ID from the last conversation used in a directory.
  - **All other forms pass through untouched and untracked** (no resume helper is started)—for example, combining flags or passing extra model/permission flags to wrapped `agy` or `opencode`, or passing leading flags or a single-word prompt to Codex `compat`.
- **Minimal resume commands:** When a wrapped launch is tracked, the reported resume command contains only the program, resume flag, and session ID. Original prompts and trailing arguments (such as extra flags after `codex resume` or `codex fork`) are not replayed.
- **Ambiguous detection:** If a single session cannot be uniquely identified, no new report is sent and a previous record may remain selected. Confirm the ID after switching sessions.

## Update or uninstall

To refresh the same agent selection after pulling updates, re-run `./rex-agent-resume install`. To change your agent selection or Codex mode, uninstall first.

```sh
./rex-agent-resume uninstall --dry-run
./rex-agent-resume uninstall
rex config check
rex config reload
```

Open a new login shell afterward. Uninstall preserves unrelated configuration and agent histories. If a managed file was edited locally, review the diff before reverting your edits.

---

See [CONTRIBUTING.md](CONTRIBUTING.md) for local tests and the manual release checklist. Licensed under [MIT](LICENSE).
