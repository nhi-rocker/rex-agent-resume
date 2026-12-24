"""Upgrade handoff for the v0.1.1 updater, which re-execs this exact file."""

import os
from pathlib import Path
import sys

if __name__ == "__main__":
    cli = str(Path(__file__).resolve().with_name("rex-agent-resume"))
    os.execv(cli, [cli, *sys.argv[1:]])
