# Agent Resume for Rex Lua

[Dashboard](../README.md) · [Agent setup](../docs/agents.md) · [Verify and troubleshoot](../docs/troubleshooting.md)

Use Rex’s built-in Lua runtime to inspect a pane or watch resume events. No Python, agent wrapper, or additional server is needed for these tools. They can run alongside the Python launchers.

## Live dashboard

Run either command from the checkout in a dedicated Rex tab. No config edits are required.

```sh
rex do ./lua/dashboard.lua demo=true
rex do ./lua/dashboard.lua --all
```

The first renders [sample data](../docs/dashboard.svg) and exits. The second checks the selected server and refreshes after process, resume, and layout events. In a new session, an empty or incomplete first scan triggers up to three retries over five seconds. After startup, only events trigger refreshes. Stop with Ctrl-C. The dashboard redraws in place. It shows session labels and the last six characters of pane IDs, so review them before sharing screenshots.

Panes needing attention come first. Each agent’s fraction is **ready / recognized**. **Ready** means Rex selected a trusted report. **Unregistered** means the dashboard recognizes an agent without a resume record. It checks foreground processes, scripts, ancestor and child names, and program status. Read failures are counted separately. The dashboard redraws when the pane resizes. Below 40 columns, or when the full view is too tall, it groups panes by status and shows issues first. If the compact view still overflows, the footer counts hidden lines. Expand the pane or dismiss the keyboard to see more.

To see the other terminals as well, run `rex do ./lua/dashboard.lua --all audit=true`. This lists shells and unidentified processes separately. The dashboard cannot identify every agent running through a shim or guarantee recovery. A conversation switch may leave an older report selected.

## Command palette

**Updating an existing shortcut?** Run [`./rex-agent-resume update`](../docs/agents.md#update-or-uninstall) from the checkout on the machine running Rex, then close and reopen the dashboard tab. For a manual update, copy both files below and reload Rex.

Copy both files next to your Rex configuration. For a default installation, run this from the repo root.

```sh
mkdir -p ~/.config/rex
cp -i lua/agent_resume.lua ~/.config/rex/agent_resume.lua
cp -i lua/dashboard.lua ~/.config/rex/agent_resume_dashboard.lua
```

If you already have the setup line, skip this step. Otherwise add it to `~/.config/rex/init.lua` outside any installer-managed section.

```lua
require("agent_resume").setup()
```

Run `rex config check && rex config reload`. Open the command palette (⌘⇧P on macOS).

- **Agent Resume Dashboard** opens a tab in your current session and focuses that pane on subsequent invocations. Close the pane to start fresh. Each session can have its own dashboard showing all sessions on the selected server. Tabs launched manually or with older versions are left alone. Install both files on the machine where the tab runs.
- **Check Agent Resume** reads only the focused pane.

From another tab, target an agent pane by ID instead.

```sh
rex do -b 'block:REPLACE_ME' agent_resume_status --json
```

| State | Meaning |
| --- | --- |
| `selected` | Rex selected a trusted program report. |
| `pending` | A trusted report exists, but none is selected. |
| `untrusted` | Reports exist but none is trusted. Review `rex config check`. |
| `empty` | No program report. Save a conversation first. |
| `unavailable` | The focused block or server could not supply records. |

The action reads `program_resume_records` and returns only a state, a display title and, when selected, a known program name. It never displays the command, conversation ID, or working directory. This checks **program reports**. An empty result does not rule out command-line detection.

## Watch changes without installing anything

From a separate Rex tab in the checkout, run:

```sh
rex do ./lua/watch.lua --all --for 5m
```

This listens for future [resume changes](https://www.superlogical.com/rex/docs/reference/events) on the selected server. Omit `--all` to watch only the current session. It prints the block ID, event reason and selection state. Stop early with Ctrl-C. Rex 1.0.1 ignores event handlers in `init.lua`, so keep this as a standalone script.

### Customize the watcher

Copy [watch.lua](watch.lua) and change its final `print` call to suit your workflow. For example, add this at the start of the callback to show only rejected reports and rule changes.

```lua
if event.reason ~= "rejected" and event.reason ~= "rules_changed" then
  return
end
```

The callback receives the affected pane as `ctx.block_id`. Keep commands and raw terminal output out of logs.

## Optional rules

The default setup changes **no trust rules**. To opt in, replace the setup line with one call containing only the options you need. Review existing rules first. Do not enable an option for a rule already managed by another tool, the Python installer or your own configuration.

```lua
require("agent_resume").setup {
  detect_agy = true,
  detect_opencode = true,
  codex_no_daemon = true,
}
```

| Option | What Rex can restore |
| --- | --- |
| `detect_agy` | Defines an agy rule for `agy --conversation <uuid>`. |
| `detect_opencode` | Enables detection on Rex’s built-in `opencode --session <id>` rule. |
| `codex_no_daemon` | Allows native Codex reports to retain `--no-daemon`. Launch with `codex --no-daemon` yourself. |

[Detection rules](https://www.superlogical.com/rex/docs/customize/resume-rules) authorize Rex to relaunch matching foreground commands automatically. They match the **original arguments**. They cannot recover a new ID from a bare `agy` or `opencode` launch or follow an in-app conversation switch. A native report takes precedence. For bare launches, see the [managed launchers](../docs/agents.md#agent-specific-options).

## Remove

Remove the setup call, run `rex config check && rex config reload`, then remove both copied files if unused. The Python uninstaller leaves these manual changes alone.

## Verification

On Rex 1.0.1, the live dashboard identified unregistered agents, the palette distinguished a selected report from an empty shell, and the watcher observed Pi reporting and clearing its record. Automated tests exercise simulated callbacks. Restart behavior needs separate verification. The [Lua API](https://www.superlogical.com/rex/docs/reference/lua) documents reading program reports. Writing terminal input sends keystrokes to the running application and cannot register a report for that process.
