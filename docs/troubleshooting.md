# Checking recovery

[Dashboard](../README.md) · [Agent setup](agents.md) · [Command palette](../lua/README.md#command-palette)

## Read the dashboard

The count beside each agent is **ready / recognized**. To include shells and unidentified processes, run `rex do ./lua/dashboard.lua --all audit=true` from the repository root. The dashboard displays session labels and short pane IDs, so review them before sharing screenshots.

| Status | What to do |
| --- | --- |
| **Ready** | Rex selected a trusted report. [Verify the conversation](#verify-before-restarting) if you switched chats. |
| **Unregistered** | Save a conversation, then check whether the agent needs [a launcher](agents.md#supported-agents). |
| **Untrusted** | Run `rex config check` and review the rule for that program. |
| **Pending** | Rex has a trusted report but hasn’t selected it. Check the pane again after startup. |

If a pane is missing, check the [launcher limitations](agents.md#scope-and-limitations). A dashboard refresh cannot add tracking to an agent that was already running when you installed its launcher.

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

## Diagnostics (`doctor`)

Run `./rex-agent-resume doctor` from a Rex login shell to check installed launchers, underlying executables, and expected Rex trust rules.

- `./rex-agent-resume doctor --verbose` — shows resolved executable paths, script launcher warnings, and the full `rex config check` report.
- `NO_COLOR=1` — keeps status checkmarks without ANSI colors. Piped or redirected output uses plain text automatically.
- **Compatible rules:** `doctor` recognizes existing rules that allow the expected command, including lists of flag alternatives. This checks the command pattern. Use `status` to verify a live report.
- **Pre-install checks:** `doctor` looks for CLIs on `PATH` and skips `fx` unless `~/.fx` or an `fx --resume` rule already exists. For a read-only check of native agents, use `./rex-agent-resume install --agents codex fx pi` and omit any you don’t use.
- **Exit status:** Exits nonzero if run outside a direct Rex pane, if the OSC 7577 token or required tools are missing, if an installed launcher or its underlying executable is unavailable, if a managed file is missing or locally modified, or if an expected rule is missing, unreadable, or customized beyond recognition.
