# Agent Resume for Rex Lua

Use Rex’s built-in Lua runtime to inspect a pane or watch resume events. No Python, agent wrapper, or additional server is needed for these tools. They can run alongside the Python launchers.

## Inspect a pane

Copy the module next to your Rex configuration. For a default installation, run this from the repo root.

```sh
mkdir -p ~/.config/rex
cp -i lua/agent_resume.lua ~/.config/rex/agent_resume.lua
```

Add this line to `~/.config/rex/init.lua` outside any installer-managed section.

```lua
require("agent_resume").setup()
```

Run `rex config check && rex config reload`. Focus an agent pane and choose **Check Agent Resume** in the command palette. From another tab, target the agent pane by ID instead.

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

[Detection rules](https://www.superlogical.com/rex/docs/customize/resume-rules) authorize Rex to relaunch matching foreground commands automatically. They match the **original arguments**. They cannot recover a new ID from a bare `agy` or `opencode` launch or follow an in-app conversation switch. A native report takes precedence. For bare launches, see the [managed launchers](../README.md#agent-specific-options).

## Remove

Remove the setup call, run `rex config check && rex config reload`, then remove the copied module if unused. The Python uninstaller leaves these manual changes alone.

## Verification

Tested with Rex 1.0.1 using `rex config check` and simulated block, palette and event callbacks. The live UI and restart behavior need separate verification. The [Lua API](https://www.superlogical.com/rex/docs/reference/lua) documents reading program reports. Writing terminal input sends keystrokes to the running application and cannot register a report for that process.
