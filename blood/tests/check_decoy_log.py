# SPDX-License-Identifier: BSD-3-Clause
"""Linux. Use only disposable loopback listeners and per-process file limits."""

import json
import os
from pathlib import Path
import resource
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager


def wait_for(predicate):
    until = time.monotonic() + 10
    while not predicate():
        assert time.monotonic() < until, "timed out waiting for log writer"
        time.sleep(.01)


def capped(size):
    # Like ENOSPC, a write straddling the boundary returns a short count.
    # Ignore the signal so the next write reports EFBIG to the worker.
    def limit():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (size, resource.RLIM_INFINITY))
    return limit


@contextmanager
def process(argv, **kwargs):
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          start_new_session=True, **kwargs) as proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=5)


def read_line(proc):
    assert select.select([proc.stdout], [], [], 10)[0], "no worker response"
    line = proc.stdout.readline()
    assert line, proc.poll()
    return line


def exercise(bridge, worker, root):
    profile, log = root / "profile", root / "cowrie.json"
    (root / "users").write_text("guest:x:fixture\n")
    profile.write_text(f'''[limits]
line_bytes=4096
[output]
json_stderr=false
xynprize=true
omit_empty=true
json_file="{log}"
[honeypot]
userdb="{root}/users"
hostname="node-lab"
[ssh]
enabled=true
address="127.0.0.1"
port=0
''')
    argv = [worker, "--config", profile]
    env = dict(os.environ, COWRIE_BRIDGE_ID="123", COWRIE_SHELL_USER="guest",
               COWRIE_SHELL_MODE="exec", COWRIE_PEER="127.0.0.1",
               COWRIE_LOCAL_IP="127.0.0.1", COWRIE_PEER_PORT="50001", COWRIE_LOCAL_PORT="2322")

    def health(limit=None):
        return subprocess.run([*argv, "--log-health"], timeout=5,
                              preexec_fn=capped(limit) if limit else None).returncode == 0

    # Keep all pre-existing lines intact. The individual staged event fits
    # the cap but only its first few bytes fit the existing JSON log.
    prefix = b'{"eventid":"fixture"}\n' * 200
    log.write_bytes(prefix)
    size = len(prefix) + 37
    with process([bridge, worker, profile]) as server:
        port = int(read_line(server))
        assert port > 1024 and port not in (2222, 22022, 11434)
        resource.prlimit(server.pid, resource.RLIMIT_FSIZE, (size, resource.RLIM_INFINITY))
        with process([*argv, "--frames"], env=env, preexec_fn=capped(size)) as shell:
            read_line(shell)
            shell.stdin.write(b"echo held\n")
            shell.stdin.flush()
            wait_for(lambda: log.stat().st_size == size)
            assert not health(size)
            with socket.create_connection(("127.0.0.1", port), timeout=4) as sock:
                assert not sock.recv(1), "SSH sent a banner during a failed append"
            assert not select.select([shell.stdout], [], [], .3)[0], "unlogged reply"
            for proc in (server, shell):
                resource.prlimit(proc.pid, resource.RLIMIT_FSIZE,
                                 (resource.RLIM_INFINITY, resource.RLIM_INFINITY))
            assert b"held" in read_line(shell)
            assert health()
            assert log.read_bytes().startswith(prefix)
            assert [json.loads(s)["input"] for s in log.read_bytes()[len(prefix):].splitlines()] == ["echo held"]
        with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
            assert sock.recv(32).startswith(b"SSH-")
        wait_for(lambda: b"cowrie.session.closed" in log.read_bytes())

    # Kill an actual writer between a short append and its retry. Only its
    # journal remains. Starting the bridge must recover it before listening.
    old = log.read_bytes()
    size = len(old) + 53
    with process([*argv, "--frames"], env=env, preexec_fn=capped(size)) as shell:
        read_line(shell)
        shell.stdin.write(b"echo torn\n")
        shell.stdin.flush()
        wait_for(lambda: log.stat().st_size == size)
        shell.kill()
        shell.wait()
        assert not log.read_bytes().endswith(b"\n")
    with process([bridge, worker, profile]) as server:
        read_line(server)
        data = log.read_bytes()
        assert data.startswith(old) and data.endswith(b"\n")
        assert json.loads(data[len(old):])["input"] == "echo torn"
        # Crash after writing the whole line but before removing the journal.
        (root / "profile.events" / "active").write_bytes(data[len(old):])
        assert health() and log.read_bytes() == data
        # A torn line left by a pre-journal image has no entry to replay.
        log.write_bytes(data + b'{"incomplete":"' + b"x" * 8192)
        assert health() and log.read_bytes() == data
        if os.geteuid():
            log.chmod(0o400)
            assert not health()
            log.chmod(0o600)
            assert health()
        for line in data.splitlines():
            json.loads(line)
    print("Decoy log exhaustion, admission, recovery and interrupted appends passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        exercise(*sys.argv[1:], Path(directory))
