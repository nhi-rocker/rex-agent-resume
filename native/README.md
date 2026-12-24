# Native CLI and agent monitor

This is the Blood port for Apple Silicon Macs. The dashboard, watcher and Rex palette actions remain Lua and work without compiling anything.

## Build

Install [Blood](https://github.com/anomalyco/blood#get-started) 0.0.22 and the Xcode Command Line Tools on macOS 15 or later. From the checkout root:

```sh
./rex-agent-resume --help
./rex-agent-resume doctor
./rex-agent-resume install --dry-run
```

The zsh entrypoint builds `native/out/rex-agent-resume` on first use and when sources change. Blood is pre-alpha. The package pins its compiler version, which Blood may download if missing. Keep the checkout and compiler available for updates. A managed agent needs only zsh and the installed executable after installation. It does not use Python, lsof or the compiler.

## How the pieces fit

- `cli.blood`, `install.blood`, `files.blood`, and `update.blood` parse commands, plan changes and apply them with rollback. `rules.blood` and `doctor.blood` inspect Rex rules and CLI prerequisites.
- `launcher.zsh` asks `route.blood` to classify an invocation. It passes only the agent name and a short mode or session ID to the monitor. It then replaces itself with the real agent, retaining its PID. Unrecognized invocations pass through.
- `monitor.blood` selects one conversation and emits authenticated OSC 7577 reports. `native.blood` declares the C boundary. `macos.c` handles libproc, kqueue, process detachment and CommonCrypto. `platform.c` handles bounded metadata reads, file modes, atomic replacement, random bytes and read-only SQLite queries using system libraries.
- The monitor waits for process exit between scans. It never searches for the newest conversation in a directory. Two successive completed scans without a unique ID clear an old Codex or agy report. OpenCode reports the requested ID once the database confirms it.
- `manage.py` only hands off upgrades started by the old Python updater. It is never called by the new entrypoint. Python remains in tests and the benchmark reference.

## Upgrading an existing checkout

Run `./rex-agent-resume update --local` after pulling this branch and building. The updater checks the prior manifest, retains the stored modes and replaces an unmodified managed `runtime.py` with the native binary. Manually installed launchers are independent. If you need to roll back, uninstall with **this** checkout before reinstalling the older release.

See the [agent guide](../docs/agents.md) for supported invocation forms and [the benchmark](../experiments/blood/README.md) for methodology. The earlier discovery benchmark is not an end-to-end performance claim for this binary.
