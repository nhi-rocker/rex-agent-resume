# Contributing

Build with [Blood 0.0.22](native/README.md) on Apple Silicon macOS, then run the suite from the repo root. Python is used for the integration tests only.

```sh
(cd native && blood test --release && blood check && blood lint)
./rex-agent-resume --help
/usr/bin/python3 -m unittest discover -s tests -v
/usr/bin/python3 -I experiments/blood/verify_monitor.py
```

The suite uses temporary home directories. Its terminal test compiles a small stand-in for each agent, opens three pseudo-terminals, and checks the exact owner PID, session ID and authentication bytes. The stubs run through symlinks, check that the agent inherited no child, and simulate interrupt delivery. A separate test checks terminal cleanup when the agent does not own the terminal session. The suite makes no model calls. Optional style checks are `ruff check .` and `ruff format --check .`.

The Lua tests use the installed Rex CLI to load temporary configurations and simulate terminal callbacks. They skip when Rex is unavailable. For a live check, follow the [Lua guide](lua/README.md) and compare the palette and watch output with a trusted test pane.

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
