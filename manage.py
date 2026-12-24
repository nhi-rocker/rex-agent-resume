"""Install launchers and maintain delimited sections of shell and Rex configuration."""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
from contextlib import suppress
import subprocess
import sys
import tempfile

SOURCE = Path(__file__).resolve().parent
APPS = ("codex", "agy", "opencode")
NATIVE = ("fx", "pi")
CODEX_COMMAND = ["codex", "resume", {"match": "uuid"}]
DAEMON_RULE = 'rex.set("resume.trust.codex.flags.--no-daemon", "keep")'
CODEX_MODES = ("native", "no-daemon", "compat")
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


def apply(changes, dry, validate=None):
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
        if not validate:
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
        if validate:
            validate()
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
    return set(old)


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


def stored_mode(record):
    # Older manifests installed a Codex wrapper. Never silently replace it.
    return record.get(
        "codex_mode", "compat" if "codex" in record["agents"] else "native"
    )


def configure(remove, agents, dry, codex_mode=None, *, update_only=False):
    root, login, config = paths()
    manifest = root / "install.json"
    if root.is_symlink() or (root / "bin").is_symlink() or manifest.is_symlink():
        raise ValueError("Installation paths must not be symlinks")
    if login.resolve() == config.resolve() or any(
        path.resolve() == root.resolve() or root.resolve() in path.resolve().parents
        for path in (login, config)
    ):
        raise ValueError("Shell, Rex and installation paths must be separate")
    if update_only and not manifest.is_file():
        raise ValueError("Installation manifest missing. No changes applied.")
    if manifest.exists():
        previous = json.loads(manifest.read_bytes())
        if previous["login"] != str(login) or previous["config"] != str(config):
            raise ValueError(
                "Shell or Rex path changed. Restore your original environment first."
            )
        if codex_mode and "codex" not in previous["agents"]:
            raise ValueError(
                "Uninstall before adding Codex to an existing installation."
            )
        if agents and set(agents) != set(previous["agents"]):
            raise ValueError("Uninstall before changing the agent selection")
        agents = previous["agents"]
        if codex_mode and codex_mode != stored_mode(previous):
            raise ValueError(
                "Uninstall before changing Codex mode. Existing launchers were left intact."
            )
        codex_mode = stored_mode(previous)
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
        if codex_mode and not agents:
            agents = ["codex"]
        agents = agents or [a for a in ("codex", "agy") if shutil.which(a)]
        if not agents:
            raise ValueError(
                "No supported agents detected. OpenCode requires explicit selection."
            )
        previous = None
    if not agents or not set(agents) <= set(APPS):
        raise ValueError("Unknown agent in manifest")
    codex_mode = codex_mode or "native"
    if codex_mode not in CODEX_MODES or (
        codex_mode != "native" and "codex" not in agents
    ):
        raise ValueError("Select codex when specifying a Codex mode")
    wrappers = [a for a in agents if a != "codex" or codex_mode == "compat"]
    if not remove and "codex" in agents:
        if codex_mode == "compat":
            print("Codex: compatibility launcher (--no-daemon and session monitor).")
        else:
            executable = shutil.which("codex")
            if not executable:
                raise ValueError("Install Codex or add it to PATH.")
            if Path(executable) == Path.home() / ".config/rex/bin/codex":
                raise ValueError(
                    "A custom Rex launcher shadows Codex. Review it before selecting native mode."
                )
            entries = rule_details()
            rules = resume_rules(entries)
            if rules is None or not any(
                accepts_command(rule, CODEX_COMMAND) for rule in rules
            ):
                raise ValueError(
                    "Check the built-in codex resume <uuid> rule with rex config check."
                )
            if codex_mode == "native":
                print("Codex: native rule configured. Verify a saved chat with status.")
            else:
                if not previous and any(
                    e.get("changes") or e["rule"].get("flags")
                    for e in entries
                    if accepts_command(e["rule"]["command"], CODEX_COMMAND)
                ):
                    raise ValueError(
                        "Existing Codex trust customization. Review rex config check before adding --no-daemon."
                    )
                print("Codex: allow native reports for codex --no-daemon.")
    if not wrappers and codex_mode == "native":
        print("No files changed.")
        return
    managed = {}
    if wrappers:
        managed[root / "runtime.py"] = ((SOURCE / "runtime.py").read_bytes(), 0o600)
    for app in wrappers:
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
    sections = [(login, section(SHELL, "#"))] if wrappers else []
    trust = {}
    if "agy" in agents:
        trust["agy"] = RULE
    if codex_mode == "no-daemon":
        trust["codex"] = DAEMON_RULE
    if trust:
        sections.append((config, section("\n".join(trust.values()), "--")))
    installed_sections = {}
    for path, block in sections:
        orig = path.read_bytes() if path.exists() else b""
        if not previous and not path.exists():
            created.append(str(path))
        if update_only and b">>> rex-agent-resume" not in orig:
            raise ValueError(
                f"Missing managed section in {path}. Review before reinstalling."
            )
        if not remove and b">>> rex-agent-resume" not in orig:
            if path == config:
                for app in trust:
                    if f"resume.trust.{app}".encode() in orig:
                        raise ValueError(
                            f"Existing {app} trust rule in {config}. Resolve manually."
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
        codex_mode=codex_mode,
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
    if update_only:
        for path in changes:
            if not path.is_file():
                raise ValueError(
                    f"Missing installed file: {path}. Review before reinstalling."
                )
        return changes
    apply(changes, dry)
    if not dry:
        if remove:
            for d in (root / "bin", root):
                if d.is_dir() and not any(d.iterdir()):
                    d.rmdir()
        print(
            "Run rex config check, then rex config reload. Open a new Rex login shell."
        )


def git(*args, data=None):
    result = subprocess.run(
        ["git", "-C", str(SOURCE), *args], input=data, stdout=subprocess.PIPE
    )
    if result.returncode:
        raise ValueError(
            f"git {args[0]} failed. Check the checkout and upstream branch."
        )
    return result.stdout.decode().strip()


def lua_updates(directory):
    changes = {}
    for source, name in (
        ("lua/agent_resume.lua", "agent_resume.lua"),
        ("lua/dashboard.lua", "agent_resume_dashboard.lua"),
    ):
        target = directory / name
        if target.is_symlink():
            raise ValueError(f"Refusing to replace symlink: {target}")
        if not target.exists():
            continue
        original = target.read_bytes()
        latest = (SOURCE / source).read_bytes()
        if original != latest:
            # These copies predate the manifest. Only replace a byte-for-byte
            # match for this exact file from the checkout's history.
            blob = git("hash-object", "--stdin", data=original)
            history = git("rev-list", "--objects", "HEAD", "--", source).splitlines()
            if f"{blob} {source}" not in history:
                raise ValueError(
                    f"Unrecognized or edited Lua file: {target}. Compare with {source} before updating."
                )
        changes[target] = (latest, 0o600)
    return changes


def update(local):
    if Path(git("rev-parse", "--show-toplevel")).resolve() != SOURCE:
        raise ValueError("Run update from a standalone Git checkout.")
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Commit or stash tracked changes before updating.")
    if not local:
        before = git("rev-parse", "--short", "HEAD")
        git("pull", "--ff-only", "--quiet")
        after = git("rev-parse", "--short", "HEAD")
        if before != after:
            print(f"Updated checkout {before} → {after}", flush=True)
            # Apply the newly checked-out installer, not the old one in memory.
            os.execv(
                sys.executable,
                [sys.executable, "-I", str(SOURCE / "manage.py"), "update", "--local"],
            )
    print("Rex Agent Resume  ·  Update", git("rev-parse", "--short", "HEAD"))
    root, login, config = paths()
    lua = lua_updates(config.parent)
    changes = {}
    if (root / "install.json").exists():
        changes = configure(False, None, False, update_only=True)
    if not lua and not changes:
        print("Checkout only. No managed files to refresh.")
        return
    needs_rex = bool(lua) or config in changes
    changes.update(lua)

    def validate():
        if (
            needs_rex
            and subprocess.run(
                ["rex", "config", "check"], stdout=subprocess.DEVNULL
            ).returncode
        ):
            raise ValueError("Rex config check failed. Restoring installed files.")

    changed = apply(changes, False, validate)
    if any(root in p.parents for p in changed):
        print("✓ Managed installation refreshed")
    for path in lua:
        if path in changed:
            print(
                "✓ Dashboard refreshed"
                if path.name == "agent_resume_dashboard.lua"
                else "✓ Command palette refreshed"
            )
    if config in changed or login in changed:
        print("✓ Managed configuration refreshed")
    if not changed:
        print("Installed files are up to date.")
    if needs_rex:
        if subprocess.run(
            ["rex", "config", "reload"], stdout=subprocess.DEVNULL
        ).returncode:
            raise ValueError(
                "Files validated and saved. Reload failed. Run rex config reload from a Rex shell."
            )
        print("✓ Rex configuration reloaded")
    if lua:
        print("Reopen any running dashboards to see changes.")
    if login in changes:
        print("Start new agent sessions in a fresh login shell.")


def rule_details():
    if not shutil.which("rex"):
        return None
    try:
        check = subprocess.run(
            ["rex", "config", "check", "--json"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        report = json.loads(check.stdout)
        if not report.get("settings_incomplete") and isinstance(
            report.get("resume_rules"), list
        ):
            return report["resume_rules"]
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ):
        pass
    return None


def resume_rules(entries):
    if entries is None:
        return None
    try:
        return [entry["rule"]["command"] for entry in entries]
    except (TypeError, KeyError):
        return None


def accepts_command(rule, expected):
    """Rex can list alternatives for literal words. Keep matchers exact."""
    if not isinstance(rule, list) or len(rule) != len(expected):
        return False
    return all(
        actual == word
        or (isinstance(word, str) and isinstance(actual, list) and word in actual)
        for actual, word in zip(rule, expected)
    )


def native_check(app, executable, rules):
    """Return a display label and an optional problem. Native tools own their rules."""
    if not executable:
        return "CLI missing", f"Install {app} or add it to PATH."
    if app == "pi":
        try:
            result = subprocess.run(
                [executable, "--version"],
                capture_output=True,
                text=True,
                timeout=4,
                check=True,
            )
            version = re.search(r"(?<![\d.])(\d+)\.(\d+)\.(\d+)\b", result.stdout)
        except (OSError, subprocess.SubprocessError):
            version = None
        if not version:
            return (
                "version unknown",
                "Check pi --version. Native resume requires Pi newer than 1.6.1.",
            )
        if tuple(map(int, version.groups())) <= (1, 6, 1):
            return "update required", "Upgrade Pi to a version newer than 1.6.1."
        flag, matcher = "--session", {"match": "uuid"}
    else:
        flag, matcher = (
            "--resume",
            {"match": "under", "dir": str(Path.home() / ".fx/sessions/v2")},
        )
    if rules is None:
        return "rule unchecked", "Could not verify Rex rules. Run rex config check."
    if any(
        accepts_command(rule, [name, flag, matcher])
        for rule in rules
        for name in (app, executable, os.path.realpath(executable))
    ):
        return "rule configured", None
    hint = (
        "Check fx's rex_resume_rule setting and its fx.lua rule in Rex."
        if app == "fx"
        else "Check the built-in Pi rule with rex config check."
    )
    return "rule missing or customized", hint


def select_agents(agents):
    """Validate explicitly selected native tools without writing launchers for them."""
    if not agents:
        return agents
    native = [app for app in NATIVE if app in agents]
    if native:
        rules = resume_rules(rule_details())
        errors = []
        for app in native:
            label, problem = native_check(app, shutil.which(app), rules)
            print(f"{app} (native)  {label}")
            if problem:
                errors.append(problem)
        if errors:
            raise ValueError(" ".join(errors))
    return [app for app in agents if app not in NATIVE]


def doctor(verbose=False):
    terminal = sys.stdout.isatty() and os.getenv("TERM") != "dumb"
    color = terminal and "NO_COLOR" not in os.environ
    unicode = terminal and (sys.stdout.encoding or "").lower() in ("utf-8", "utf8")

    def style(text, code):
        return f"\033[{code}m{text}\033[0m" if color else text

    def mark(ok):
        if ok is None:
            return style("–" if unicode else "-", "33")
        if ok:
            return style("✓" if unicode else "+", "32")
        return style("✗" if unicode else "x", "31")

    arrow = style("→" if unicode else ">", "36")

    root, login, config = paths()
    manifest = root / "install.json"
    installed = json.loads(manifest.read_bytes()) if manifest.exists() else {}
    legacy = Path.home() / ".config/rex/bin"
    bindir = root / "bin" if installed else legacy
    agents = installed.get("agents", [app for app in APPS if (legacy / app).is_file()])
    mode = (
        "Managed installation"
        if installed
        else ("Custom launchers" if agents else "Pre-install check")
    )
    problems = []
    details = [
        f"Launcher directory: {bindir}",
        f"Shell: {login}",
        f"Rex config: {config}",
    ]
    pane = os.getenv("REX_BLOCK", "").startswith("block:")
    token = bool(os.getenv("OSC7577_TOKEN"))
    if not pane or not token or os.getenv("TMUX") or os.getenv("STY"):
        problems.append("Open a new Rex login shell outside tmux or screen.")
    tools = {
        name: shutil.which(name)
        for name in ("rex", "/bin/zsh", "/usr/bin/python3", "/usr/sbin/lsof")
    }
    for tool, path in tools.items():
        details.append(f"{tool}: {path or 'missing'}")
        if not path:
            problems.append(f"Install {tool} or check its path.")

    entries = rule_details()
    rules = resume_rules(entries)
    codex_mode = (
        stored_mode(installed)
        if installed
        else ("compat" if "codex" in agents else "native")
    )
    if tools["rex"] and rules is None:
        problems.append("Could not verify Rex rules. Run rex config check.")
    expected = {
        "codex": CODEX_COMMAND,
        "claude": ["claude", "--resume", {"match": "uuid"}],
        "agy": ["agy", "--conversation", {"match": "uuid"}],
        "opencode": ["opencode", "--session", {"match": "id"}],
    }
    rows = []
    search = os.pathsep.join(
        p for p in os.get_exec_path() if os.path.realpath(p) != os.path.realpath(bindir)
    )
    native_count = 0
    for app in (*APPS, "claude"):
        wrapper = bindir / app
        real = shutil.which(app, path=search)
        details.append(f"{app}: {real or 'missing'}")
        if app == "codex" and codex_mode != "compat" and (real or app in agents):
            native_count += 1
            if not real:
                problems.append("Install Codex or add it to PATH.")
            label = "native CLI" if codex_mode == "native" else "native --no-daemon"
            trusted = rules is not None and any(
                accepts_command(rule, CODEX_COMMAND) for rule in rules
            )
            if trusted and codex_mode == "no-daemon":
                trusted = any(
                    accepts_command(e["rule"]["command"], CODEX_COMMAND)
                    and e["rule"].get("flags", {}).get("--no-daemon") == "keep"
                    for e in entries
                )
            if not trusted:
                problems.append("Check the Codex resume rule with rex config check.")
            desc = "rule configured" if trusted else "rule missing or unchecked"
            rows.append((app, f"{mark(bool(real))} {label:<19} {mark(trusted)} {desc}"))
            continue
        trusted = (
            None
            if rules is None
            else any(accepts_command(rule, expected[app]) for rule in rules)
        )
        if app not in agents:
            if real and (trusted or app == "claude"):
                native_count += 1
                label = "compatible rule" if trusted else "check Rex rule"
                rows.append(
                    (app, f"{mark(True)} {'CLI detected':<19} {mark(trusted)} {label}")
                )
                if rules is not None and not trusted:
                    problems.append(
                        f"Check the resume rule for {app} with rex config check."
                    )
            elif not agents and app != "claude":
                rows.append(
                    (
                        app,
                        mark(True if real else None)
                        + (" CLI found" if real else " CLI not found"),
                    )
                )
            continue
        active = shutil.which(app) == str(wrapper) and wrapper.is_file()
        available = active and bool(real) and os.path.realpath(real) != str(wrapper)
        if not active:
            launcher = "launcher inactive"
            problems.append(f"Check command -v {app} in a new Rex tab.")
        elif not available:
            launcher = "CLI missing"
            problems.append(f"Install {app} or add it to PATH.")
        else:
            launcher = "compat launcher" if app == "codex" else "launcher active"
            with open(real, "rb") as f:
                if f.read(2) == b"#!":
                    details.append(
                        f"{app} uses a script launcher. Child processes may prevent tracking."
                    )
        if rules is None:
            trust = "rule unchecked"
        elif trusted:
            trust = "rule configured" if expected[app] in rules else "compatible rule"
        else:
            trust = "rule missing or customized"
            problems.append(f"Check the resume rule for {app} with rex config check.")
        rows.append((app, f"{mark(available)} {launcher:<19} {mark(trusted)} {trust}"))
    for app in NATIVE:
        executable = shutil.which(app)
        if not executable:
            continue
        # The unrelated JSON viewer is also named fx.
        if (
            app == "fx"
            and not (Path.home() / ".fx").is_dir()
            and not any(
                isinstance(cmd, list)
                and len(cmd) == 3
                and (
                    cmd[1] == "--resume"
                    or isinstance(cmd[1], list)
                    and "--resume" in cmd[1]
                )
                and str(cmd[0]).split("/")[-1] == "fx"
                for cmd in rules or []
            )
        ):
            continue
        native_count += 1
        details.append(f"{app}: {executable}")
        label, problem = native_check(app, executable, rules)
        rows.append(
            (app, f"{mark(True)} {'native CLI':<19} {mark(not problem)} {label}")
        )
        if problem and problem not in problems:
            problems.append(problem)
    for name, expected_hash in installed.get("hashes", {}).items():
        file = root / name
        if not file.is_file() or digest(file.read_bytes()) != expected_hash:
            problems.append(f"Review missing or modified file {name}.")

    title = style("Rex Agent Resume", "1;36")
    separator = "·" if unicode else "-"
    print(f"{title}  {separator}  {style(mode, '2')}")
    print(
        f"{mark(pane)} Rex pane {'detected' if pane else 'missing'}    "
        f"{mark(token)} OSC 7577 {'available' if token else 'unavailable'}"
    )
    print()
    for app, label in rows:
        print(f"  {style(app.ljust(10), '1')} {label}")
    print()
    if problems:
        print(style("! Needs attention", "1;33"))
        for problem in problems:
            print(f"  {arrow} {problem}")
    elif not agents and not native_count:
        print(f"{arrow} ./rex-agent-resume install --dry-run")
    else:
        print(f"{mark(True)} {style('Checks passed', '1;32')}")
        print(f"{arrow} Verify a live pane with ./rex-agent-resume status <block-id>")
    if verbose:
        print("\n" + "\n".join(details))
        if tools["rex"]:
            full = subprocess.run(
                ["rex", "config", "check"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            print(full.stdout.rstrip())
    return int(bool(problems))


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
            modes = cmd.add_mutually_exclusive_group()
            modes.add_argument(
                "--codex-mode",
                choices=CODEX_MODES,
                help="native (default), no-daemon (Rex rule only), or compat (monitored launcher)",
            )
            modes.add_argument(
                "--no-daemon",
                action="store_const",
                const="no-daemon",
                dest="codex_mode",
                help="alias for --codex-mode no-daemon",
            )
            cmd.add_argument(
                "--agents",
                choices=APPS + NATIVE,
                nargs="+",
                help="default: installed Codex and agy. fx and pi are checked without installing wrappers",
            )
    sub.add_parser(
        "update", help="fast-forward this checkout and refresh installed files"
    ).add_argument(
        "--local",
        action="store_true",
        help="refresh from the current checkout without pulling",
    )
    sub.add_parser("doctor").add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="show paths, launcher warnings and full Rex diagnostics",
    )
    sub.add_parser("status").add_argument(
        "block", nargs="?", default=os.getenv("REX_BLOCK")
    )
    args = parser.parse_args()
    if args.action == "update":
        update(args.local)
        return 0
    if args.action == "status":
        return status(args.block)
    if args.action == "doctor":
        return doctor(args.verbose)
    codex_mode = getattr(args, "codex_mode", None)
    if codex_mode and args.agents and "codex" not in args.agents:
        parser.error("--codex-mode requires codex in --agents")
    agents = select_agents(getattr(args, "agents", None))
    if agents == []:
        print("Native support detected. No files changed.")
        return 0
    configure(args.action == "uninstall", agents, args.dry_run, codex_mode)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError) as error:
        sys.exit(f"rex-agent-resume: {error}")
