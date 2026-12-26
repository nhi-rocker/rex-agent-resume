# Contributing

On Apple Silicon macOS, install [Blood 0.0.22](native/README.md) and Xcode Command Line Tools. Run the suite from the repo root:

```sh
./tests/run.zsh
```

The suite uses Blood tests, isolated zsh CLI tests with temporary homes and Git repositories, and a C harness for pseudo-terminals and SQLite fixtures. It uses macOS system tools including `jq`. No live agents or model calls are needed. To run the separate [private Rex restart test](benchmarks/README.md#isolated-restart-test), use `./benchmarks/verify_restart.zsh` in a regular terminal.

The Lua tests use the installed Rex CLI to load temporary configurations and simulate terminal callbacks. They skip when Rex is unavailable. For the dashboard, run `./benchmarks/verify_dashboard_restart.zsh` to check same-pane restore on a private Rex server. For a live check, follow the [Lua guide](lua/README.md) and compare the palette and watch output with a trusted test pane.

## Before proposing a change

- Cover one observable behavior per test. Include a pass-through test when adding a supported CLI invocation.
- Keep launch arguments out of diagnostic output. Never use a working directory’s newest conversation as a fallback.
- Use generated fixtures. Do not commit real transcripts, terminal snapshots, IDs, tokens, private paths, or account settings.
- For bug reports, include macOS, Rex and CLI versions, the command shape with arguments redacted, and whether Rex selected the record.

## Manual release checks

1. Use a disposable macOS account with a clean Rex setup. Exercise install, repeated install, reload and uninstall. Compare the shell and Rex files with their originals.
2. Launch two conversations in the same directory for each agent. Confirm unique IDs and the correct owner in each pane. Check explicit resume separately. For Codex, repeat in native, no-daemon, and compatibility modes. Verify the first two leave the executable path unchanged and only compatibility mode starts a monitor.
3. Switch conversations. Document whether the original or current ID was saved. Exit one agent normally and verify Rex clears it.
4. With work safely saved, restart the test machine and check restored conversations and working directories. Record per-agent results separately from simulation results.
5. Verify noninteractive and non-Rex invocations keep their arguments. Review staged changes for personal information before sharing.
