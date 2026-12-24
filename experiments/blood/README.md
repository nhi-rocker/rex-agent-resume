# Finding an agy session without spawning lsof

What costs more in a Rex resume monitor, matching a conversation ID or finding the process’s open files? This macOS experiment compares the existing Python implementation, the same Python matcher with a native file reader, and a Blood prototype using the same reader.

All data is synthetic. The harness holds files open in its own process. No running agent, Rex session, credentials or real conversation data is required.

## Reproduce

Use Apple Silicon, the Xcode Command Line Tools and [Blood](https://github.com/anomalyco/blood#get-started). Run from this directory.

```sh
blood --version
blood test --release && blood check && blood lint &&
blood build discovery.main -o ./discovery &&
/usr/bin/python3 -I compare.py --runs 31 --workers 20
```

For a quick Python-only baseline without Blood, use `/usr/bin/python3 -I compare.py --baseline`. Run the harness rather than invoking a worker from your shell. Each native scan inspects the worker’s direct parent.

## What gets measured

- **Python + lsof** calls the shipping `runtime.current("agy", pid)`. It launches `lsof` and processes its output on every scan.
- **Python + libproc** loads the same C adapter as Blood using `ctypes`, then passes paths to the shipping `runtime.discover`. This control isolates the effect of dropping the subprocess.
- **Blood + libproc** calls the adapter via an extern service and performs its own UUID matching.

[macos.c](macos.c) uses the SDK’s descriptor and vnode structures. It checks the process’s open file descriptors and returns NUL-delimited paths to the worker. A short read or a failed query fails the scan. [native.blood](native.blood) grows its buffer from 16 KiB up to 16 MiB before giving up. [main.blood](main.blood) accepts only one unique lowercase UUID lock directly under the fixture directory.

The harness checks 12 path-only cases in each language. Then it runs 10 live checks per implementation, opening and closing real files under a persistent worker. These cover an empty session, unrelated files, duplicate descriptors, ambiguous sessions, switching IDs and a listing larger than the initial buffer.

For timing, the same parent keeps 101 fixture files open. Cold timings include launching the executable and waiting for exit. For warm timings, the harness starts 20 workers per implementation, warms each one, and times 31 sequential request/response cycles on one while the others wait. Each ping includes pipe I/O, descriptor enumeration and ID selection. The separate parser-only test uses ten times as many warm samples. All timings are medians after warm-up.

RSS is the median peak resident set reported by `wait4` for each worker. It includes shared pages and does not measure total private memory or the separate lsof process. The test does not measure idle CPU, simultaneous polling throughput or the memory used by agents.

## Results on one Mac

macOS 27.3.1, arm64, system Python 3.9.6, Blood 0.0.22, shipping runtime at `715dc85`. Blood executable size was 185,334 bytes.

| Implementation | Startup + live scan | Warm live scan | Peak RSS per worker |
| --- | ---: | ---: | ---: |
| Python + lsof | 121.490 ms | 28.495 ms | 20.86 MiB |
| Python + libproc | 96.612 ms | 0.505 ms | 21.16 MiB |
| Blood + libproc | 2.834 ms | 0.169 ms | 1.70 MiB |

Changing the file reader alone gave Python a 56× faster warm scan. Using Blood with the same native adapter cut another 0.336 ms per scan (about 3×). The combined result was about 169× faster than the original scan. An earlier run of the same workload produced 27.656, 0.509 and 0.168 ms respectively.

The original monitor waits 2 seconds before discovery and 12 seconds between subsequent checks. This benchmark measures work per scan, not time to resume, and those waits still dominate user-visible latency. Blood’s lower memory use may matter more when many sessions are open.

This is a discovery experiment only. The worker does not watch arbitrary PIDs, handle the detached launcher's lifecycle, register a resume record, or replace the shipping runtime. Production use would also require testing permissions, descriptor churn and PID lifetime with the actual agents.
