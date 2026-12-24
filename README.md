# rex-agent-resume

**Which coding agents will come back after a restart?** See which panes have a trusted resume record in [Rex](https://www.superlogical.com/rex/docs/features/session-restore) and which need attention before you reboot.

![Six panes ready and two to check. OpenCode and agy each have one ready pane and one that needs attention.](docs/dashboard.svg)

## Try the live dashboard

Run this in a dedicated Rex tab. The dashboard uses Rex’s built-in Lua runtime. It needs no installation, Python, or config changes.

```sh
git clone https://github.com/nhi-rocker/rex-agent-resume.git ~/rex-agent-resume &&
cd ~/rex-agent-resume &&
rex do ./lua/dashboard.lua --all
```

The dashboard is read-only. **Ready** means Rex selected a trusted resume record. It doesn’t guarantee a successful restart. Panes that need attention appear first, with a suggested next step for each issue. Press **Ctrl-C** to exit.

Prefer the command palette? [Set up **Agent Resume Dashboard**](lua/README.md#command-palette) to open it once per session and jump back to it anytime.

## Native CLI

The optional CLI and agent monitors use [Blood](native/README.md) with a macOS C adapter. Building the CLI requires an Apple Silicon Mac running macOS 15+, Blood 0.0.22, and Xcode Command Line Tools. Installed launchers run without Python or `lsof`. The Lua dashboard works independently.

## Supported agents

Codex, Claude Code, fx, and Pi can use native resume. Optional macOS launchers support Antigravity CLI (`agy`), OpenCode 2 (experimental), and Codex compatibility mode.

## Guides

- [Set up an agent](docs/agents.md) · Choose a launcher or check native support.
- [Verify before restarting](docs/troubleshooting.md) · Check a specific conversation or troubleshoot a missing report.
- [Lua tools](lua/README.md) · Inspect a pane, configure detection rules, or adapt the [event watcher](lua/watch.lua).
- [Update or uninstall](docs/agents.md#update-or-uninstall) · Run `./rex-agent-resume update` from your checkout to upgrade.
- [Benchmarks](benchmarks/README.md) · Compare Python and Blood session discovery on macOS.

See [CONTRIBUTING.md](CONTRIBUTING.md) for local tests and the manual release checklist. Licensed under [MIT](LICENSE).
