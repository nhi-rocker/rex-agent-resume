# Agent session discovery benchmarks

Measure the current Blood implementation on an Apple Silicon Mac with [Blood 0.0.22](../native/README.md) and Xcode Command Line Tools. From the repository root:

```sh
./benchmarks/compare.zsh
```

The harness opens synthetic files in a private temporary directory. It launches the native worker against the harness’s own descriptors. No Rex installation, model calls, or real agent data are needed.

## Method

The harness checks 10 live cases including duplicate file descriptors, ambiguous conversations, switching IDs and a listing larger than the initial buffer. It then holds 101 fixture files open and reports three medians:

- **Startup + scan** measures a fresh process through exit, including descriptor lookup.
- **Warm scan** measures one request and response through pipes, including lookup. There are 31 sequential samples after warm-up, with 20 workers alive and one active.
- **Peak RSS** uses each worker’s high-water mark from `wait4`. This includes shared pages. It is not total private memory, idle CPU, or concurrent throughput.

The Blood worker uses [macOS libproc](../native/macos.c) through [Blood’s FFI](../native/native.blood) to look up the conversation. This measures discovery, not time to restore an agent.

## Historical comparison

The following results came from the original discovery prototype. The [v0.2.0 benchmark harness](https://github.com/nhi-rocker/rex-agent-resume/tree/v0.2.0/experiments/blood) preserves the three-way comparison and Python reference. The current harness measures only the native worker. Its executable now includes the rest of the CLI, so startup and memory results may differ.

macOS 27.3.1, arm64, system Python 3.9.6, Blood 0.0.22, Python reference at `715dc85`. The original Blood discovery prototype was 185,334 bytes.

| Implementation | Startup + live scan | Warm live scan | Peak RSS per worker |
| --- | ---: | ---: | ---: |
| Python + lsof | 121.490 ms | 28.495 ms | 20.86 MiB |
| Python + libproc | 96.612 ms | 0.505 ms | 21.16 MiB |
| Blood + libproc | 2.834 ms | 0.169 ms | 1.70 MiB |

Changing the file reader alone gave Python a 56× faster warm scan. Using Blood with the same native adapter cut another 0.336 ms per scan (about 3×). The combined result was about 169× faster than the original scan. An earlier run of the same workload produced 27.656, 0.509 and 0.168 ms respectively.

The original monitor waits 2 seconds before discovery and 12 seconds between subsequent checks. This benchmark measures work per scan, not time to resume, and those waits still dominate user-visible latency. Blood’s lower memory use may matter more when many sessions are open.

The discovery benchmark above was measured before the monitor was added and excludes registration and lifecycle overhead. Production use would require testing permissions, descriptor churn, restarts and PID lifetime with the actual agent in Rex.

## Try the monitor

Run `./tests/run.zsh` from the repository root to exercise the launchers in real pseudo-terminals with stand-in agents. The harness validates the exact owner PID, session ID and signed OSC report, switches conversations, and checks cleanup after exit.

### Isolated restart test

For the Lua dashboard, run `./benchmarks/verify_dashboard_restart.zsh` on macOS with Rex and jq installed. It turns restore on and off without editing `init.lua`, checks that the same pane responds to new activity after a private server restart, and verifies that a different script and an extra argument are excluded on a second restart. No native build is needed.

Run `./benchmarks/verify_restart.zsh` from the repository root in a regular terminal after building. It uses a private Rex socket, state directory, home and compiled agy stand-in. It stops only the server it starts, then verifies the restored pane ID and arguments.

### Optional live test

In a fresh Rex tab with an existing trust rule for `agy --conversation <uuid>`, launch a **new** test conversation. The underlying agy must be on PATH. Avoid running other agy resume hooks at the same time.

```sh
cd benchmarks
echo "$REX_BLOCK"
./agy-blood
```

From another pane in the benchmarks directory, check the first pane’s ID after agy has opened a conversation:

```sh
../rex-agent-resume status 'block:REPLACE_ME'
```

A trusted record validates registration. Confirm the ID locally before testing a restart. The restore command runs ordinary `agy`, so the next session will use whatever integration your shell normally provides. This experiment does not install itself on subsequent launches.

### Design

The zsh launcher runs a helper and then replaces itself with agy. The helper forks once in a single-threaded process, detaches from the agent’s process group and registers a macOS kqueue exit event before allowing the launcher to continue. It only monitors the original launcher PID. The helper checks once a second, reports only changes, and uses the system CommonCrypto SHA-256 implementation to authenticate [OSC 7577](https://www.superlogical.com/rex/docs/build/program-resume) reports. The token stays out of the command line. No Python interpreter or lsof process runs on this path.

Two consecutive successful scans without a unique lock clear an existing report. A failed scan does not count as an empty result. The helper exits when the agent dies. Headless commands, redirected input/output, nested tmux or screen sessions, and launches outside Rex pass through.
