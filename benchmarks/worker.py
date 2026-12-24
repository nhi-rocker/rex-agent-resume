"""Benchmark-only adapter for the shipping Python discovery function."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests/reference"))
import runtime  # noqa: E402


def native_paths(read):
    import ctypes

    size = 16384
    while size <= 16777216:
        buf = ctypes.create_string_buffer(size)
        n = read(buf, size)
        if n == -2:
            size *= 2
            continue
        if n < 0:
            raise SystemExit("incomplete descriptor scan")
        return (Path(os.fsdecode(item)) for item in buf[:n].split(b"\0") if item)
    raise SystemExit("too many open paths")


reader = None
if sys.argv[1] == "--libproc":
    import ctypes

    reader = ctypes.CDLL(sys.argv[2]).parent_paths
    reader.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    reader.restype = ctypes.c_int64
    del sys.argv[1:3]

persistent = os.getenv("REX_BENCH_WORKER") == "1"
paths = sys.argv[2:]
while not persistent or sys.stdin.buffer.read(1):
    if reader is not None:
        result = runtime.discover("agy", native_paths(reader))
    elif sys.argv[1] == "--parent":
        result = runtime.current("agy", os.getppid())
    else:
        result = runtime.discover("agy", map(Path, paths))
    print(result or "", flush=True)
    if not persistent:
        break
