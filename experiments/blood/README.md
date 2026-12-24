# Does a native helper make Rex session discovery faster?

This experiment isolates **one operation** from the agy monitor in `runtime.py`. Given the canonical presence directory and the paths open in one process, return the unique lowercase UUID of an immediate `.lock` file, or an empty line on ambiguity. The inputs are synthetic. No live Rex sessions, agent CLIs, or terminal tokens are needed.

## Run

From this directory on macOS, measure the Python baseline first.

```sh
/usr/bin/python3 -I compare.py --baseline
```

With the [Blood toolchain](https://github.com/anomalyco/blood#get-started) on PATH, run the comparison. The prototype follows the [pre-alpha language guide](https://github.com/anomalyco/blood/blob/dev/skills/blood/SKILL.md). Record the compiler version alongside results.

```sh
blood --version
blood test && blood check && blood lint &&
blood build discovery.main -o ./discovery &&
/usr/bin/python3 -I compare.py
```

Both programs must pass the same 12 cases, including duplicate descriptors, two distinct conversations, malformed UUIDs and unrelated directories. Timings are medians after one warm-up. Set `--runs 50` to increase the default of 15. The warm parser loops use ten times that many samples.

## Reading the results

- Startup measures a fresh process plus a scan of 101 synthetic paths. Python imports the shipped runtime. Blood runs the built executable.
- The long-lived Python monitor pays startup once. For steady state the harness holds those 101 files open, measures `lsof` on itself, parses a captured listing in memory, then calls the real Python poll. Independent medians need not add up.
- Do not compare Blood startup directly with a warm Python poll. Blood does not yet enumerate descriptors, track process exit, write OSC reports or perform cryptography.

If listing descriptors dominates, the interesting follow-up is a native descriptor lookup versus `lsof`, with the same process and open files. A faster parser alone would have little effect. Measure resident memory and CPU separately before considering any change to the live launcher.

## First run on Apple Silicon

macOS 27.3.1, system Python 3.9.6, Blood 0.0.22, Python runtime from commit `715dc85`. Reproduce after building with `/usr/bin/python3 -I compare.py --runs 31 --workers 20`.

| Measurement | Python | Blood |
| --- | ---: | ---: |
| Correct results | 12/12 | 12/12 |
| Fresh process through exit, including one scan | 91.103 ms | 2.372 ms |
| Warm request and response, including pipe I/O | 0.303 ms | 0.009 ms |
| Median peak RSS per worker | 21.02 MiB | 1.67 MiB |

The Blood executable was 168,470 bytes. The harness started 20 workers of each implementation in turn, kept all 20 alive, and timed 310 serial requests to one of them. Each request rescans the same arguments and returns the ID. Memory comes from each process’s `wait4` high-water mark. These figures include shared pages, so multiplying by 20 would overstate the total private memory. They describe the discovery workers, not 20 complete agents.

The shipping Python poll took 26.736 ms. Running `lsof` alone took 25.991 ms, and processing the same kind of captured output in Python took 0.420 ms. The difference in worker startup and memory is worth exploring. The hot path still spends most of its time outside the parser.

The workloads are equivalent at the input/output boundary. Python imports the complete runtime and resolves paths on each request. Blood is a specialized scanner given a pre-resolved directory. These are implementation measurements on one machine, not a general comparison of languages. Idle CPU and total private memory remain unmeasured.
