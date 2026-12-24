"""Restart only a private temporary Rex server. Never use the user's live endpoint."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent

# A real executable named agy lets Rex check process identity. After restore
# it records exactly what Rex passed, without contacting a model or account.
STUB = r"""
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
int main(int argc, char **argv) {
    const char *home = getenv("HOME"), *block = getenv("REX_BLOCK");
    if (!home || !block || chdir(home)) return 1;
    if (argc == 1) {
        if (open(".gemini/antigravity-cli/presence/UUID.lock", O_RDONLY) < 0) return 2;
    } else {
        FILE *f = fopen("restored.tmp", "w");
        if (!f) return 3;
        fprintf(f, "%s\n", block);
        for (int i = 1; i < argc; i++) fprintf(f, "%s\n", argv[i]);
        if (fclose(f) || rename("restored.tmp", "restored")) return 4;
    }
    for (;;) pause();
}
"""


def run_test(home):
    rex = shutil.which("rex")
    if not rex:
        raise SystemExit("Rex CLI required")
    sid = str(uuid.uuid4())
    sock = home / "test.sock"
    endpoint = "unix://" + str(sock)
    config = home / "init.lua"
    config.write_text(
        'rex.set("resume.trust.agy", { command = { "agy", "--conversation", rex.match.uuid } })\n'
    )
    env = dict(
        HOME=str(home),
        ZDOTDIR=str(home),
        TMPDIR=str(home),
        USER=os.environ["USER"],
        SHELL="/bin/zsh",
        TERM="xterm-256color",
        PATH=f"{home}:/usr/bin:/bin:/usr/sbin",
        REX_CONFIG=str(config),
    )
    shutil.copy(HERE.parents[1] / "native/out/rex-agent-resume", home / "discovery")
    shutil.copy(HERE / "agy-blood", home / "agy-blood")
    (home / ".zshenv").write_text(
        'export HOME="$ZDOTDIR" PATH="$ZDOTDIR:/usr/bin:/bin:/usr/sbin"\n'
    )
    (home / ".zlogin").write_text('export PATH="$ZDOTDIR:/usr/bin:/bin:/usr/sbin"\n')
    (home / ".zshrc").write_text('print -r -- "$REX_BLOCK" > "$ZDOTDIR/ready"\n')
    locks = home / ".gemini/antigravity-cli/presence"
    locks.mkdir(parents=True)
    (locks / (sid + ".lock")).touch()
    src = home / "stub.c"
    src.write_text(STUB.replace("UUID", sid))
    subprocess.run(["/usr/bin/cc", str(src), "-o", str(home / "agy")], check=True)

    def cli(*args, starting=False):
        result = subprocess.run(
            [rex, "--server", endpoint, "--autostart=false", *args],
            env=env,
            cwd=home,
            text=True,
            timeout=5,
            capture_output=True,
        )
        if starting and result.returncode == 4:
            return None
        if result.returncode:
            detail = result.stderr.strip() or f"exit {result.returncode}"
            raise SystemExit(f"rex {args[0]}: {detail}")
        return result.stdout

    def wait_for(server, check, description):
        until = time.monotonic() + 20
        while time.monotonic() < until:
            if server.poll() is not None:
                raise SystemExit((home / "server.log").read_text()[-800:])
            try:
                value = check()
                if value:
                    return value
            except FileNotFoundError:
                pass
            time.sleep(0.2)
        raise SystemExit(
            f"Timed out waiting for {description}. "
            + (home / "server.log").read_text()[-500:]
        )

    @contextmanager
    def private_server():
        with (home / "server.log").open("w") as log:
            server = subprocess.Popen(
                [
                    rex,
                    "server",
                    "run",
                    "--listen",
                    endpoint,
                    "--state-dir",
                    str(home / "state"),
                    "--config",
                    str(config),
                ],
                cwd=home,
                env=env,
                stdout=log,
                stderr=log,
            )
            try:
                wait_for(
                    server,
                    lambda: sock.exists() and cli("ls", "--json", starting=True),
                    "isolated Rex startup",
                )
                yield server
            finally:
                if server.poll() is None:
                    server.terminate()
                    server.wait(timeout=15)

    with private_server() as server:
        # Use the test server's SHELL. Rex only accepts --shell with a command.
        cli(
            "new",
            "test",
            "-c",
            str(home),
            "--env",
            f"ZDOTDIR={home}",
            "--env",
            f"HOME={home}",
        )
        block = wait_for(
            server, lambda: (home / "ready").read_text().strip(), "private shell"
        )
        if not block.startswith("block:"):
            raise SystemExit("Missing private block ID")
        cli(
            "send",
            "-b",
            block,
            '[[ "$HOME" == "$ZDOTDIR" && "$(command -v agy)" == "$ZDOTDIR/agy" ]] && "$ZDOTDIR/agy-blood"',
        )
        cli("send-key", "-b", block, "enter")

        def selected():
            result = json.loads(
                cli("block", "call", "-b", block, "program_resume_records")
            )
            return any(
                r.get("chosen")
                and r.get("trusted")
                and r.get("command") == ["agy", "--conversation", sid]
                for r in result.get("records", [])
            )

        wait_for(server, selected, "a trusted report from Blood")
        print("PASS: isolated Rex selected the expected conversation", flush=True)
    with private_server() as server:
        args = wait_for(
            server,
            lambda: (home / "restored").read_text().splitlines(),
            "restored test agent",
        )
        if args != [block, "--conversation", sid]:
            raise SystemExit("Wrong pane or arguments after restart")
        print(
            "PASS: Rex restarted the test agent with the same pane and conversation ID"
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="rex-test-", dir="/private/tmp") as tmp:
        run_test(Path(tmp))
