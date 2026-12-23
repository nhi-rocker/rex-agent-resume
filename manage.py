"""Install launchers and maintain delimited sections of shell and Rex configuration."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from contextlib import suppress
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
    return f"{comment} >>> rex-agent-resume >>>\n{body}\n{comment} <<< rex-agent-resume <<<\n".encode()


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
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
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
    made = []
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
                for directory in reversed(path.parents):
                    if not directory.exists():
                        directory.mkdir(mode=0o700)
                        made.append(directory)
                write(path, data, mode)
            done.append(path)
    except BaseException:
        for path in reversed(done):
            data, mode = old[path]
            if data is None:
                path.unlink(missing_ok=True)
            else:
                write(path, data, mode)
        for directory in reversed(made):
            with suppress(OSError):
                directory.rmdir()
        raise


def update_section(path, orig, block, previous, remove):
    """Keep a separator only where needed, and validate the previously installed body."""
    key = str(path)
    lines = block.splitlines(keepends=True)
    start, end = lines[0], lines[-1]
    if b">>> rex-agent-resume" in orig or b"<<< rex-agent-resume" in orig:
        if not previous or orig.count(start) != 1 or orig.count(end) != 1:
            raise ValueError(f"Unmanaged or duplicate section in {path}")
        prefix, _, rest = orig.partition(start)
        body, marker, suffix = rest.partition(end)
        existing = start + body + marker
        # v1 had fixed sections and always inserted a leading newline.
        old = previous.get("sections", {}).get(key)
        expected = old["body"].encode() if old else block
        if (
            not marker
            or existing != expected
            or (prefix and not prefix.endswith(b"\n"))
        ):
            raise ValueError(f"Modified installation block in {path}")
        if old:
            # Remove only the separator we added and only if the prefix hasn't changed.
            if (
                old["separator"]
                and prefix.endswith(b"\n")
                and digest(prefix[:-1]) == old["prefix"]
            ):
                prefix = prefix[:-1]
        elif prefix.endswith(b"\n"):
            prefix = prefix[:-1]
    else:
        if remove:
            return orig, None
        prefix, suffix = orig, b""
    sep = b"\n" if prefix and not prefix.endswith(b"\n") else b""
    if remove:
        return prefix + (sep if suffix else b"") + suffix, None
    metadata = dict(body=block.decode(), separator=bool(sep), prefix=digest(prefix))
    return prefix + sep + block + suffix, metadata


def digest(data):
    return hashlib.sha256(data).hexdigest()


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
        # A failed pre-manifest install in the initial release could leave
        # an empty bin directory. Never adopt a directory containing files.
        if root.exists():
            for entry in root.iterdir():
                if entry != root / "bin" or not entry.is_dir() or any(entry.iterdir()):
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
        text = f'#!/bin/zsh -f\nexec /usr/bin/python3 -I "${{0:A:h:h}}/runtime.py" {app} "$@"\n'
        managed[root / "bin" / app] = (text.encode(), 0o700)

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
    installed_sections = {}
    for path, block in sections:
        orig = path.read_bytes() if path.exists() else b""
        if not previous and not path.exists():
            created.append(str(path))
        if not remove and b">>> rex-agent-resume" not in orig:
            if path == config and b"resume.trust.agy" in orig:
                raise ValueError(
                    f"Existing agy trust rule in {config}. Resolve manually."
                )
            if path == login and b".config/rex/bin" in orig:
                raise ValueError(
                    "Existing Rex wrappers detected. Avoid stacking launchers."
                )
        data, meta = update_section(path, orig, block, previous, remove)
        if meta:
            installed_sections[str(path)] = meta
        elif not path.exists():
            continue
        changes[path] = (None if not data and str(path) in created else data, 0o600)
    record = dict(
        agents=sorted(set(agents)),
        created=created,
        login=str(login),
        config=str(config),
        hashes=hashes,
        sections=installed_sections,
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
    pane = os.getenv("REX_BLOCK", "").startswith("block:")
    token = bool(os.getenv("OSC7577_TOKEN"))
    print("Rex pane:", pane, "OSC 7577 available:", token)
    ok = pane and token and not (os.getenv("TMUX") or os.getenv("STY"))
    for tool in ("rex", "/bin/zsh", "/usr/bin/python3", "/usr/sbin/lsof"):
        path = shutil.which(tool)
        print(tool, path or "missing")
        ok = ok and bool(path)
    manifest = root / "install.json"
    installed = json.loads(manifest.read_bytes()) if manifest.exists() else {}
    if not installed:
        print("No installation found. Checking prerequisites only.")
    for app in APPS:
        wrapper = root / "bin" / app
        search = os.pathsep.join(
            p
            for p in os.get_exec_path()
            if os.path.realpath(p) != os.path.realpath(root / "bin")
        )
        real = shutil.which(app, path=search)
        print(app, real or "missing")
        if app not in installed.get("agents", []):
            continue
        active = shutil.which(app) == str(wrapper) and wrapper.is_file()
        if not active or not real or os.path.realpath(real) == str(wrapper):
            print(app, "launcher or underlying executable missing from PATH")
            ok = False
            continue
        print(app, "launcher active")
        with open(real, "rb") as f:
            if f.read(2) == b"#!":
                print(
                    "Warning: script launcher. If it spawns a child instead of exec, session tracking may fail."
                )
    for name, expected in installed.get("hashes", {}).items():
        file = root / name
        if not file.is_file() or digest(file.read_bytes()) != expected:
            print("Missing or modified:", file)
            ok = False
    if not shutil.which("rex"):
        return 1
    result = subprocess.run(["rex", "config", "check"])
    return result.returncode or int(not ok)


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
