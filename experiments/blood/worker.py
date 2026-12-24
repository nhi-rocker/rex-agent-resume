"""Benchmark-only adapter for the shipping Python discovery function."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import runtime  # noqa: E402

persistent = os.getenv("REX_BENCH_WORKER") == "1"
paths = sys.argv[2:]
while not persistent or sys.stdin.buffer.read(1):
    print(runtime.discover("agy", map(Path, paths)) or "", flush=True)
    if not persistent:
        break
