"""The author's workbench: one MCP tool, `run`, by which a coding harness builds, runs and measures in its own copy of the system, in a container.

An author that is a strong model in a harness (`author_way: coding-harness`, maintain.py) is told what is to get better and how it is judged, and finds its own way
there. For that it has to be able to try things. Its commands run in the image that the trials run in, without a network, with nothing of the operator's
but the copy it works in: no case that is hidden from it is there. What it finds is practice and decides nothing: the trial does, afterwards, on
cases that it never saw.

    python -m morphogen.bench SETTINGS.json      # an MCP server on stdin and stdout; `maintain` writes the settings and starts the harness with them
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import threading
import time
from pathlib import Path

from .sandbox import PREFIX, Sandbox, SandboxError, hosts

SHOWN = 20_000          # characters of a command's output, its beginning and its end
KEPT = 1 << 20          # bytes of its beginning, and of its end, that are held at all
LONGEST = 1800          # seconds for one command


def settings(sandbox: Sandbox, image: str, label: str, work: Path, home: Path) -> dict:
    return {"engine": sandbox.engine, "image": image, "network": sandbox.network, "memory": sandbox.memory, "processes": sandbox.processes,
            "label": label, "work": str(work), "home": str(home), "hosts": str(hosts(home.parent / "hosts"))}


def shown(out: str) -> str:
    half = SHOWN // 2
    return out if len(out) <= SHOWN else f"{out[:half]}\n[... {len(out) - SHOWN} characters left out ...]\n{out[-half:]}"


def execute(c: dict, command: str, timeout_s: int = 600) -> tuple[str, int | None, float]:
    """What it says, its exit code (None: it was stopped, for it did not end in time) and its seconds."""
    s, name = Sandbox(c["engine"], c["image"], c["network"], c["memory"], c["processes"]), PREFIX + secrets.token_hex(6)
    limit = max(1, min(int(timeout_s), LONGEST))
    # What it writes belongs to the operator's own user, who removes it: with rootless Podman that is root in there, with Docker the same number
    user = "0:0" if s.engine == "podman" else f"{os.getuid()}:{os.getgid()}"
    args = [*s.start(name, c["label"], limit, user), "-v", f"{c['work']}:/src:Z", "-v", f"{c['home']}:/home/author:Z", "-v", f"{c['hosts']}:/etc/hosts:ro,Z",
            "-e", "HOME=/home/author", "-w", "/src", "--entrypoint", "sh", s.image, "-c", command]
    began, head, tail = time.monotonic(), bytearray(), bytearray()
    try:
        p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as e:
        raise SandboxError(f"sandbox: {s.engine}: {e.strerror}") from None

    def read() -> None:         # all of it, or the command would wait; but no more is kept than this, whatever it says
        while got := p.stdout.read1(65536):
            room = KEPT - len(head)
            head.extend(got[:max(room, 0)])
            tail.extend(got[max(room, 0):])
            if len(tail) > 2 * KEPT:
                del tail[:-KEPT]
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        code = p.wait(limit)
    except subprocess.TimeoutExpired:
        code = None
        s.end(name)
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
    reader.join(5)
    if not reader.is_alive():
        p.stdout.close()
    return (bytes(head) + bytes(tail)).decode(errors="replace"), code, time.monotonic() - began


def run(c: dict, command: str, timeout_s: int = 600) -> str:
    """Runs it, and gives its output, exit code and time, in words."""
    out, code, s = execute(c, command, timeout_s)
    end = f"stopped: no end in {max(1, min(int(timeout_s), LONGEST))} s" if code is None else f"exit {code}"
    return f"{shown(out)}\n[{end}, {s:.1f} s with the container's start]"


def main() -> None:
    from mcp.server.mcpserver import MCPServer
    c = json.loads(Path(sys.argv[1]).read_text())
    server = MCPServer(name="bench", instructions="`run` is the only way to run anything: in a container that has this folder as /src.")

    @server.tool(name="run")
    def tool(command: str, timeout_s: int = 600) -> str:
        """Runs a shell command in a container without a network, with this folder as /src, where it starts, and an own HOME that is kept. What it
        writes anywhere else is gone afterwards. Gives its output, exit code and time."""
        return run(c, command, timeout_s)
    server.run()


if __name__ == "__main__":
    main()
