"""Install launchers and maintain delimited sections of shell and Rex configuration."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

SOURCE = Path(__file__).resolve().parent
APPS = ("codex", "agy", "opencode")
SHELL = """if [[ ${REX_BLOCK-} == block:* ]]; then
  path=("$HOME/.local/share/rex-agent-resume/bin" "${(@)path:#$HOME/.local/share/rex-agent-resume/bin}")
fi"""
RULE = 'rex.set("resume.trust.agy", { command = { "agy", "--conversation", rex.match.uuid } })'


def section(body, comment):
    return f"\n{comment} >>> rex-agent-resume >>>\n{body}\n{comment} <<< rex-agent-resume <<<\n".encode()


def paths():
    home = Path.home()
    root = home / ".local/share/rex-agent-resume"
    login = Path(os.getenv("ZDOTDIR") or home) / ".zlogin"
    config = Path(
        os.getenv("REX_CONFIG")
        or Path(os.getenv("XDG_CONFIG_HOME") or home / ".config") / "rex/init.lua"
    )
    if not all(p.is_absolute() for p in (login, config)):
        raise ValueError("Use absolute paths for shell and Rex configuration")
    return root, login, config


def write(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            os.fchmod(fd, mode)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def apply(changes, dry):
    old = {}
    for path, (data, mode) in changes.items():
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Refusing to replace {path}")
        before = path.read_bytes() if path.exists() else None
        if before == data:
            continue
        old[path] = (
            before,
            path.stat().st_mode & 0o777 if before is not None else mode,
        )
        print(("Remove " if data is None else "Write ") + str(path))
    if dry:
        return
    done = []
    try:
        for path, (before, mode) in old.items():
            if (
                path.is_symlink()
                or (path.read_bytes() if path.exists() else None) != before
            ):
                raise ValueError(f"File changed during installation: {path}")
            data = changes[path][0]
            if data is None:
                path.unlink()
            else:
                write(path, data, mode)
            done.append(path)
    except BaseException:
        for path in reversed(done):
            data, mode = old[path]
            if data is None:
                path.unlink(missing_ok=True)
            else:
                write(path, data, mode)
        raise


def configure(remove, agents, dry):
    root, login, config = paths()
    manifest = root / "install.json"
    if root.is_symlink() or (root / "bin").is_symlink() or manifest.is_symlink():
        raise ValueError("Installation paths must not be symlinks")
    if login.resolve() == config.resolve() or any(
        path.resolve() == root.resolve() or root.resolve() in path.resolve().parents
        for path in (login, config)
    ):
        raise ValueError("Shell, Rex and installation paths must be separate")
    if manifest.exists():
        previous = json.loads(manifest.read_bytes())
        if previous["login"] != str(login) or previous["config"] != str(config):
            raise ValueError(
                "Shell or Rex path changed. Restore your original environment first."
            )
        if agents and set(agents) != set(previous["agents"]):
            raise ValueError("Uninstall before changing the agent selection")
        agents = previous["agents"]
    elif remove:
        print("No installation found.")
        return
    else:
        if root.exists() and any(root.iterdir()):
            raise ValueError(f"Unmanaged directory: {root}")
        agents = agents or [a for a in ("codex", "agy") if shutil.which(a)]
        if not agents:
            raise ValueError(
                "No supported agents detected. OpenCode requires explicit selection."
            )
        previous = None
    if not agents or not set(agents) <= set(APPS):
        raise ValueError("Unknown agent in manifest")
    managed = {root / "runtime.py": ((SOURCE / "runtime.py").read_bytes(), 0o600)}
    for app in agents:
        text = f'#!/bin/zsh -f\nexec /usr/bin/python3 -I "${{0:a:h:h}}/runtime.py" {app} "$@"\n'
        managed[root / "bin" / app] = (text.encode(), 0o700)

    def digest(data):
        return hashlib.sha256(data).hexdigest()

    hashes = {
        str(p.relative_to(root)): digest(data) for p, (data, _) in managed.items()
    }
    if previous:
        for p in managed:
            if (
                p.exists()
                and digest(p.read_bytes())
                != previous["hashes"][str(p.relative_to(root))]
            ):
                raise ValueError(f"Locally edited file: {p}")
    changes = {
        p: (None if remove else data, mode) for p, (data, mode) in managed.items()
    }
    created = [] if not previous else previous["created"]
    sections = [(login, section(SHELL, "#"))]
    if "agy" in agents:
        sections.append((config, section(RULE, "--")))
    for path, block in sections:
        orig = path.read_bytes() if path.exists() else b""
        if not previous and not path.exists():
            created.append(str(path))
        if orig.count(block) == 1:
            if not previous:
                raise ValueError(f"Unmanaged block in {path}")
            data = orig.replace(block, b"", 1) if remove else orig
        elif b">>> rex-agent-resume" in orig or b"<<< rex-agent-resume" in orig:
            raise ValueError(f"Modified installation block in {path}")
        elif remove:
            continue
        else:
            if path == config and b"resume.trust.agy" in orig:
                raise ValueError(
                    f"Existing agy trust rule in {config}. Resolve manually."
                )
            if path == login and b".config/rex/bin" in orig:
                raise ValueError(
                    "Existing Rex wrappers detected. Avoid stacking launchers."
                )
            data = orig + block
        changes[path] = (None if not data and str(path) in created else data, 0o600)
    record = dict(
        agents=sorted(set(agents)),
        created=created,
        login=str(login),
        config=str(config),
        hashes=hashes,
    )
    changes[manifest] = (
        None if remove else (json.dumps(record, indent=2) + "\n").encode(),
        0o600,
    )
    apply(changes, dry)
    if not dry:
        if remove:
            for d in (root / "bin", root):
                if d.is_dir() and not any(d.iterdir()):
                    d.rmdir()
        print(
            "Run rex config check, then rex config reload. Open a new Rex login shell."
        )


def doctor():
    root, login, config = paths()
    print("Installation:", root)
    print("Shell:", login)
    print("Rex config:", config)
    print(
        "Rex pane:",
        bool(os.getenv("REX_BLOCK")),
        "OSC 7577 available:",
        bool(os.getenv("OSC7577_TOKEN")),
    )
    for tool in ("rex", "zsh", "lsof", *APPS):
        print(tool, shutil.which(tool) or "missing")
    for app in APPS:
        wrapper = root / "bin" / app
        if wrapper.is_file():
            print(
                app,
                "launcher active"
                if shutil.which(app) == str(wrapper)
                else "launcher missing from front of PATH",
            )
    if shutil.which("rex"):
        return subprocess.run(["rex", "config", "check"]).returncode
    return 1


def status(block):
    if not block:
        raise ValueError("Supply a Rex block ID or run inside Rex")
    result = subprocess.run(
        ["rex", "block", "call", "-b", block, "program_resume_records"],
        stdout=subprocess.PIPE,
    )
    if result.returncode:
        return result.returncode
    for record in json.loads(result.stdout).get("records", []):
        if record.get("chosen") and record.get("trusted"):
            print("Selected by Rex:", record.get("program", "unknown"))
            return 0
    print("No trusted resume record selected.")
    return 1


def main():
    parser = argparse.ArgumentParser(
        prog="rex-agent-resume", description="Manage local Rex agent resume launchers"
    )
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("install", "uninstall"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--dry-run", action="store_true")
        if name == "install":
            cmd.add_argument(
                "--agents",
                choices=APPS,
                nargs="+",
                help="default: installed Codex and agy",
            )
    sub.add_parser("doctor")
    sub.add_parser("status").add_argument(
        "block", nargs="?", default=os.getenv("REX_BLOCK")
    )
    args = parser.parse_args()
    if args.action == "status":
        return status(args.block)
    if args.action == "doctor":
        return doctor()
    configure(args.action == "uninstall", getattr(args, "agents", None), args.dry_run)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError) as error:
        sys.exit(f"rex-agent-resume: {error}")
