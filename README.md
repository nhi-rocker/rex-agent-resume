# rex-agent-resume

**Which coding agents will come back after a restart?** See which panes have a trusted resume record in [Rex](https://www.superlogical.com/rex/docs/features/session-restore) and which need attention before you reboot.

![Six panes ready and two to check. OpenCode and agy each have one ready pane and one that needs attention.](docs/dashboard.svg)

## Set up with a coding agent

Paste this prompt into your coding agent.

```text
Set up https://github.com/nhi-rocker/rex-agent-resume in Rex.
Add the dashboard to my command palette and check which agents already
support resume. Ask before enabling automatic dashboard restore or
installing optional launchers.
```

## Try the live dashboard

Run this in a dedicated Rex tab. The dashboard uses Rex’s built-in Lua runtime. It needs no installation, Python, or config changes.

```sh
git clone https://github.com/nhi-rocker/rex-agent-resume.git ~/rex-agent-resume &&
cd ~/rex-agent-resume &&
rex do ./lua/dashboard.lua --all
```

The dashboard is read-only. **Ready** means Rex selected a trusted resume record. It doesn’t guarantee a successful restart. Panes that need attention appear first, with a suggested next step for each issue. Press **Ctrl-C** to exit.

Search for **Agent Resume** in the [command palette](lua/README.md#command-palette) to find all three shortcuts. To [keep the dashboard in the same pane across restarts](lua/README.md#restore-the-dashboard-after-a-restart), choose **Agent Resume · Reopen dashboard on restart → Enable**.

## Native CLI

The optional CLI builds on first use. On Apple Silicon with macOS 15+, install [Blood 0.0.22](https://github.com/anomalyco/blood#get-started) and Xcode Command Line Tools, then run this in Rex:

```sh
cd ~/rex-agent-resume
./rex-agent-resume install && rex config check && rex config reload
```

The default install checks Codex’s native rule and adds a launcher for Antigravity CLI (`agy`) if present. Open a **new Rex tab** and run `./rex-agent-resume doctor` from the repo. See the [build guide](native/README.md#build) and [agent-specific options](docs/agents.md#agent-specific-options).

## Supported agents

Codex, Claude Code, fx, and Pi can use native resume. Optional macOS launchers support Antigravity CLI (`agy`), OpenCode 2 (experimental), and Codex compatibility mode.

## Guides

- [Set up an agent](docs/agents.md) · Choose a launcher or check native support.
- [Verify before restarting](docs/troubleshooting.md) · Check a specific conversation or troubleshoot a missing report.
- [Lua tools](lua/README.md) · Inspect a pane, configure detection rules, or adapt the [event watcher](lua/watch.lua).
- [Update or uninstall](docs/agents.md#update-or-uninstall) · Run `./rex-agent-resume update` from your checkout to upgrade.
- [Benchmarks](benchmarks/README.md) · Measure native session discovery and see the original Python comparison.

See [CONTRIBUTING.md](CONTRIBUTING.md) for local tests and the manual release checklist. Licensed under [MIT](LICENSE).
