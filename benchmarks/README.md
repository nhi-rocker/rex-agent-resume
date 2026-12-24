# Agent session discovery benchmarks

What costs more in a Rex resume monitor, matching a conversation ID or finding the process’s open files? This macOS experiment compares the original Python implementation, the same Python matcher with a native file reader, and the Blood implementation using the same reader.

All benchmark data is synthetic. The harness holds files open in its own process. No running agent, Rex session, credentials or real conversation data is required.

## Reproduce the discovery benchmark

Use Apple Silicon, the Xcode Command Line Tools and [Blood](https://github.com/anomalyco/blood#get-started). Run from this directory.

```sh
blood --version
(cd ../native && blood test --release && blood check && blood lint) &&
../rex-agent-resume --help &&
/usr/bin/python3 -I compare.py --runs 31 --workers 20
```

For a quick Python-only baseline without Blood, use `/usr/bin/python3 -I compare.py --baseline`. Run the harness rather than invoking a worker from your shell. Each native scan inspects the worker’s direct parent.

## What gets measured

- **Python + lsof** calls the reference `runtime.current("agy", pid)`. It launches `lsof` and processes its output on every scan.
- **Python + libproc** loads the same C adapter as Blood using `ctypes`, then passes paths to the Python reference `runtime.discover`. This control isolates the effect of dropping the subprocess.
- **Blood + libproc** calls the adapter via an extern service and performs its own UUID matching.

[macos.c](../native/macos.c) uses the SDK’s descriptor and vnode structures. It checks the process’s open file descriptors and returns NUL-delimited paths to the worker. A short read or a failed query fails the scan. [native.blood](../native/native.blood) grows its buffer from 16 KiB up to 16 MiB before giving up. [main.blood](../native/main.blood) accepts only one unique lowercase UUID lock directly under the fixture directory.

The harness checks 12 path-only cases in each language. Then it runs 10 live checks per implementation, opening and closing real files under a persistent worker. These cover an empty session, unrelated files, duplicate descriptors, ambiguous sessions, switching IDs and a listing larger than the initial buffer.

For timing, the same parent keeps 101 fixture files open. Cold timings include launching the executable and waiting for exit. For warm timings, the harness starts 20 workers per implementation, warms each one, and times 31 sequential request/response cycles on one while the others wait. Each ping includes pipe I/O, descriptor enumeration and ID selection. The separate parser-only test uses ten times as many warm samples. All timings are medians after warm-up.

RSS is the median peak resident set reported by `wait4` for each worker. It includes shared pages and does not measure total private memory or the separate lsof process. The test does not measure idle CPU, simultaneous polling throughput or the memory used by agents.

## Results on one Mac

macOS 27.3.1, arm64, system Python 3.9.6, Blood 0.0.22, Python reference at `715dc85`. The original Blood discovery prototype was 185,334 bytes. The commands above now build the full CLI, so expect different startup and memory measurements.

| Implementation | Startup + live scan | Warm live scan | Peak RSS per worker |
| --- | ---: | ---: | ---: |
| Python + lsof | 121.490 ms | 28.495 ms | 20.86 MiB |
| Python + libproc | 96.612 ms | 0.505 ms | 21.16 MiB |
| Blood + libproc | 2.834 ms | 0.169 ms | 1.70 MiB |

Changing the file reader alone gave Python a 56× faster warm scan. Using Blood with the same native adapter cut another 0.336 ms per scan (about 3×). The combined result was about 169× faster than the original scan. An earlier run of the same workload produced 27.656, 0.509 and 0.168 ms respectively.

The original monitor waits 2 seconds before discovery and 12 seconds between subsequent checks. This benchmark measures work per scan, not time to resume, and those waits still dominate user-visible latency. Blood’s lower memory use may matter more when many sessions are open.

The discovery benchmark above was measured before the monitor was added and excludes registration and lifecycle overhead. Production use would require testing permissions, descriptor churn, restarts and PID lifetime with the actual agent in Rex.

## Try the monitor

The standalone macOS launcher runs the native monitor without installing it or changing Rex configuration. From this directory, build and run the terminal tests first.

```sh
(cd ../native && blood test --release && blood check && blood lint) &&
../rex-agent-resume --help &&
/usr/bin/python3 -I verify_monitor.py -v
```

The tests run a fake agy in two pseudo-terminals using different random terminal tokens and the same working directory. They compare reports against Python, switch conversations, check stale-record clearing and verify that the terminal closes promptly. No model calls are made.

### Isolated restart test

Run `/usr/bin/python3 -I verify_restart.py` in a normal terminal after building. It uses a temporary Rex socket, state directory, home and compiled agy stand-in. It checks that Rex selects the report, stops only the server process it started, then starts it again and compares the recovered block ID and arguments. It does not restart your working Rex server or use a paid agent.

### Optional live test

In a fresh Rex tab with an existing trust rule for `agy --conversation <uuid>`, launch a **new** test conversation. The underlying agy must be on PATH. Avoid running other agy resume hooks at the same time.

```sh
echo "$REX_BLOCK"
./agy-blood
```

From another pane in this directory, check the first pane’s ID after agy has opened a conversation:

```sh
../rex-agent-resume status 'block:REPLACE_ME'
```

A trusted record validates registration. Confirm the ID locally before testing a restart. The restore command runs ordinary `agy`, so the next session will use whatever integration your shell normally provides. This experiment does not install itself on subsequent launches.

### Design

The zsh launcher runs a helper and then replaces itself with agy. The helper forks once in a single-threaded process, detaches from the agent’s process group and registers a macOS kqueue exit event before allowing the launcher to continue. It only monitors the original launcher PID. The helper checks once a second, reports only changes, and uses the system CommonCrypto SHA-256 implementation to authenticate [OSC 7577](https://www.superlogical.com/rex/docs/build/program-resume) reports. The token stays out of the command line. No Python interpreter or lsof process runs on this path.

Two consecutive successful scans without a unique lock clear an existing report. A failed scan does not count as an empty result. The helper exits when the agent dies. Headless commands, redirected input/output, nested tmux or screen sessions, and launches outside Rex pass through.
