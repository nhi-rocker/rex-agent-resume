"""Isolated agy discovery comparison; never inspect another user's processes."""

import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import select
import statistics
import subprocess
import sys
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def python_id(paths):
    if sys.path[0] != str(ROOT):
        sys.path.insert(0, str(ROOT))
    import runtime

    return runtime.discover("agy", (Path(path) for path in paths)) or ""


def median_ms(fn, runs):
    fn()
    timings = []
    for _ in range(runs):
        start = time.perf_counter_ns()
        fn()
        timings.append((time.perf_counter_ns() - start) / 1e6)
    return statistics.median(timings)


def warm_workers(command, expected, runs, count):
    def ping(child):
        child.stdin.write(b".")
        child.stdin.flush()
        if not select.select([child.stdout], [], [], 5)[0]:
            raise SystemExit("worker timeout")
        if child.stdout.readline() != expected:
            raise SystemExit("unexpected worker response")

    with ExitStack() as stack:
        children = []
        for _ in range(count):
            child = stack.enter_context(
                subprocess.Popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    env=dict(os.environ, REX_BENCH_WORKER="1"),
                )
            )
            children.append(child)
            ping(child)
        latency = median_ms(lambda: ping(children[0]), runs * 10)
        for child in children:
            child.stdin.close()
        peaks = []
        for child in children:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            if child.returncode != 0:
                raise SystemExit("worker failed")
            peaks.append(usage.ru_maxrss)
        unit = 1024**2 if sys.platform == "darwin" else 1024
        print(
            f"  warm round trip: {latency:.3f} ms; median peak RSS per worker ({count} workers): {statistics.median(peaks) / unit:.2f} MiB"
        )


def compare(home, baseline, runs, workers):
    directory = home / ".gemini/antigravity-cli/presence"
    directory.mkdir(parents=True)
    sid = str(uuid.UUID(int=1234))
    good = str(directory / (sid + ".lock"))
    other = str(directory / (str(uuid.UUID(int=1235)) + ".lock"))
    noise = [str(home / f"fixture-{i}") for i in range(100)]
    cases = [
        ([], ""),
        (noise, ""),
        ([good], sid),
        ([good, good], sid),
        ([good, other], ""),
        ([str(home / Path(good).name)], ""),
        ([good.replace(".lock", ".lock.old")], ""),
        ([good.replace(sid, sid.upper())], ""),
        ([good.replace(sid, "x" * 36)], ""),
        ([str(directory / "nested" / Path(good).name)], ""),
        ([str(directory / ("é" * 18 + ".lock"))], ""),
        (noise + [good], sid),
    ]
    candidates = {"Python": [sys.executable, "-I", str(HERE / "worker.py")]}
    os.environ.pop("REX_BENCH_WORKER", None)
    if not baseline:
        candidates["Blood"] = [str(HERE / "discovery")]
    for name, cmd in candidates.items():

        def launch(paths):
            return subprocess.check_output([*cmd, str(directory), *paths], timeout=10)

        for paths, expected in cases:
            if launch(paths) != (expected + "\n").encode():
                raise SystemExit(f"{name}: incorrect result for {paths!r}")
        latency = median_ms(lambda: launch(noise + [good]), runs)
        print(
            f"{name}: {len(cases)} cases passed; startup + one scan: {latency:.3f} ms"
        )
        warm_workers(
            [*cmd, str(directory), *noise, good], (sid + "\n").encode(), runs, workers
        )
    paths = noise + [good]
    warm = median_ms(lambda: python_id(paths), runs * 10)
    print(f"Python: warm scan only: {warm:.3f} ms")
    if sys.platform == "darwin":
        import runtime

        with ExitStack() as stack:
            for path in paths:
                stack.enter_context(open(path, "xb"))

            def list_files():
                return subprocess.check_output(
                    ["/usr/sbin/lsof", "-nP", "-p", str(os.getpid()), "-Fn0"], timeout=4
                )

            listing = list_files()

            def parse():
                result = runtime.discover(
                    "agy",
                    (
                        Path(os.fsdecode(field[1:]))
                        for field in listing.split(b"\0")
                        if field.startswith(b"n/")
                    ),
                )
                if result != sid:
                    raise SystemExit(
                        "Could not find the fixture in the captured listing"
                    )

            print(f"lsof only: {median_ms(list_files, runs):.3f} ms")
            print(
                f"Python: cached lsof output scan: {median_ms(parse, runs * 10):.3f} ms"
            )

            def poll():
                if runtime.current("agy", os.getpid()) != sid:
                    raise SystemExit("lsof did not report the fixture lock")

            print(
                f"Python: warm scan including lsof (own process): {median_ms(poll, runs):.3f} ms"
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--runs", type=int, default=15)
    parser.add_argument("--workers", type=int, default=1)
    options = parser.parse_args()
    if not 1 <= options.workers <= 20:
        parser.error("workers must be between 1 and 20")
    if options.runs < 1:
        parser.error("runs must be positive")
    with tempfile.TemporaryDirectory(prefix="rex experiment ") as tmp:
        home = Path(tmp).resolve()
        os.environ["HOME"] = str(home)
        os.environ.pop("OSC7577_TOKEN", None)
        compare(home, options.baseline, options.runs, options.workers)
