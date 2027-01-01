# SPDX-License-Identifier: BSD-3-Clause
"""Run from blood/ with bridge and worker paths. Loopback only.

Hang-ups during simulated delays, multi-line commands, and log or storage failures."""
from pathlib import Path
import json
import os
import socket
import subprocess
import sys
import tempfile
import time

BRIDGE, WORKER = sys.argv[1:3]
CLIENT = "C:/Program Files/Git/usr/bin/ssh.exe" if os.name == "nt" else "ssh"
SCRIPT = b"if true\nthen echo yes\nfi\necho 'one\ntwo'\n"


def rows(log):
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def typed(log):
    return [r["input"] for r in rows(log) if r["eventid"] == "cowrie.command.input"]


def wait_for(test, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.05)
    return False


def until(sock, marker):
    data = b""
    while marker not in data:
        chunk = sock.recv(4096)
        assert chunk, data
        data += chunk
    return data


with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    db, log = root / "userdb.txt", root / "cowrie.json"
    db.write_text("guest:x:fixture\n")
    files = root / "files"
    files.mkdir()
    ask = root / "ask"
    ask.write_bytes(b"#!/bin/sh\necho fixture\n")
    ask.chmod(0o700)
    env = dict(os.environ, SSH_ASKPASS=ask.as_posix(), SSH_ASKPASS_REQUIRE="force", DISPLAY=":0")

    def profile(name, target=log, idle=30, extra=()):
        text = (Path("cowrie.toml").read_text().replace("etc/userdb.txt", db.as_posix())
                .replace('json_file = ""', f'json_file = "{target.as_posix()}"')
                .replace('quarantine_dir = ""', f'quarantine_dir = "{files.as_posix()}"')
                .replace("enabled = false\naddress", "enabled = true\naddress").replace('"0.0.0.0"', '"127.0.0.1"')
                .replace("port = 2322", "port = 0").replace("port = 2323", "port = 0")
                .replace("max_connections = 16", "max_connections = 1").replace("idle_timeout = 180", f"idle_timeout = {idle}"))
        for old, new in extra:
            assert old in text
            text = text.replace(old, new)
        path = root / name
        path.write_text(text)
        return path

    def ssh(port, *args):
        return [CLIENT, "-F", "/dev/null", "-p", str(port), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                "-o", "PreferredAuthentications=password", *args]

    def closed():
        return sum(r["eventid"] == "cowrie.session.closed" for r in rows(log))

    # Telnet
    with subprocess.Popen([WORKER, "--config", profile("telnet.toml"), "--telnet"], stdout=subprocess.PIPE) as server:
        try:
            port = int(server.stdout.readline())

            def login():
                sock = socket.create_connection(("127.0.0.1", port), timeout=8)
                until(sock, b"login: ")
                sock.sendall(b"guest\r\nfixture\r\n")
                until(sock, b"$ ")
                return sock

            with login() as sock:
                sock.sendall(b"sleep 20\r\n")
                time.sleep(0.5)
            began = time.monotonic()
            with login() as sock:
                assert time.monotonic() - began < 3, "a hung-up Telnet visitor kept the slot"
                sock.sendall(SCRIPT.replace(b"\n", b"\r\n") + b"sleep 1\r\nuname -r\r\nexit\r\n")
                seen = b""
                while chunk := sock.recv(4096):
                    seen += chunk
                assert b"yes" in seen and b"6.12.48+deb13-amd64" in seen, seen
        finally:
            server.kill()
            server.wait()
    script = SCRIPT.decode().splitlines()
    assert typed(log) == ["sleep 20", *script, "sleep 1", "uname -r", "exit"], typed(log)

    # SSH
    log.unlink()
    with subprocess.Popen([BRIDGE, WORKER, profile("ssh.toml")], stdout=subprocess.PIPE, text=True) as server:
        try:
            port = int(server.stdout.readline())
            visitor = subprocess.Popen(ssh(port, "guest@127.0.0.1", "sleep 20"), env=env, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            assert wait_for(lambda: typed(log) == ["sleep 20"], 8), rows(log)
            visitor.kill()
            visitor.communicate()
            assert wait_for(lambda: closed() == 1, 4), "a hung-up SSH visitor kept the slot"
            many = subprocess.run(ssh(port, "guest@127.0.0.1", "echo one\necho two; hostname"), env=env,
                                  stdin=subprocess.DEVNULL, capture_output=True, timeout=12)
            assert many.stdout == b"one\ntwo\nsvr04\n", many
            assert typed(log)[-1] == "echo one\\x0aecho two; hostname", typed(log)
            assert wait_for(lambda: closed() == 2, 4)
            shell = subprocess.run(ssh(port, "-tt", "guest@127.0.0.1"), env=env, input=SCRIPT.replace(b"\n", b"\r") + b"exit\r",
                                   capture_output=True, timeout=12)
            assert b"yes" in shell.stdout, shell
            assert typed(log)[-len(script) - 1:] == [*script, "exit"], typed(log)
            assert wait_for(lambda: closed() == 3, 4)
            for count, tty in enumerate(("-T", "-tt"), 4):
                result = subprocess.run(ssh(port, tty, "guest@127.0.0.1",
                                            'echo "$SSH_CONNECTION|$SSH_CLIENT|$SSH_TTY"'),
                                        env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=12)
                connection, client, device = result.stdout.strip().split(b"|")
                peer, source, local, service = connection.split()
                assert peer == local == b"127.0.0.1" and service == b"22" and source.isdigit()
                assert client.split() == [peer, source, service]
                assert device == (b"/dev/pts/0" if tty == "-tt" else b"")
                assert wait_for(lambda: closed() == count, 4)
        finally:
            server.kill()
            server.wait()

    # A local relay names the visitor.
    log.unlink()
    relay = profile("relay.toml", extra=[("proxy_protocol = false", "proxy_protocol = true"), ("omit_empty = false", "omit_empty = true")])
    with subprocess.Popen([BRIDGE, WORKER, relay], stdout=subprocess.PIPE, text=True) as server:
        try:
            port = int(server.stdout.readline())
            for header in (b"SSH-2.0-direct\r\n", b"PROXY TCP4 nonsense\r\n"):
                with socket.create_connection(("127.0.0.1", port), timeout=4) as sock:
                    sock.sendall(header)
                    try:
                        assert sock.recv(10) == b""
                    except ConnectionError:
                        pass
            with socket.create_connection(("127.0.0.1", port), timeout=4) as sock:
                sock.sendall(b"PROXY TCP4 192.0.2.44 192.0.2.1 40022 22\r\nSSH-2.0-relayed\r\n")
                assert sock.recv(8) == b"SSH-2.0-"
            assert wait_for(lambda: closed() == 1, 4)
            seen = {(r["src_ip"], r["src_port"], r["dst_ip"], r["dst_port"]) for r in rows(log)}
            assert not any(value in ("", []) for r in rows(log) for value in r.values()), rows(log)
            assert seen == {("192.0.2.44", 40022, "192.0.2.1", 22)}, seen
        finally:
            server.kill()
            server.wait()

    # A log that can't be written: no listener, and no visitor once it breaks later.
    missing = root / "missing" / "cowrie.json"
    for args in ([WORKER, "--config", profile("bad.toml", missing), "--telnet"], [BRIDGE, WORKER, profile("bad.toml", missing)]):
        assert subprocess.run(args, capture_output=True, timeout=8).returncode, "started without a log"
    later = root / "later"
    later.mkdir()
    with subprocess.Popen([BRIDGE, WORKER, profile("later.toml", later / "cowrie.json")], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True) as server:
        try:
            port = int(server.stdout.readline())
            (later / "cowrie.json").unlink()
            later.rename(root / "gone")
            blind = subprocess.run(ssh(port, "guest@127.0.0.1", "pwd"), env=env, stdin=subprocess.DEVNULL,
                                   capture_output=True, timeout=12)
            assert b"/home/guest" not in blind.stdout and blind.returncode, blind
        finally:
            server.kill()
            server.wait()

    # A simulated delay can't outlast the idle limit.
    stdio = subprocess.run([WORKER, "--config", profile("idle.toml", idle=1), "--frames"], input=b"sleep 9\npwd\n",
                           capture_output=True, timeout=5)
    assert b"/home/guest" not in stdio.stdout, stdio

    # Captured files stop at the total limit.
    small = profile("small.toml", extra=[("storage_mb = 1024", "storage_mb = 1")])
    for i, code in ((1, 0), (2, 1)):
        upload = subprocess.run([WORKER, "--config", small, "--upload"], input=bytes([i]) * 700000, capture_output=True, timeout=8)
        assert upload.returncode == code, (i, upload)
    assert len(list(files.iterdir())) == 1

    # Rotation keeps every record, under a name the log follower looks for.
    log.write_bytes(b'{"eventid":"old"}\n' * 2000000)
    # The oldest rotated log goes. Files that only share the prefix stay.
    mine = [root / f"cowrie.json.{i:04}.backup" for i in range(9)]
    aged = [root / f"cowrie.json.{1700000000000000000 + i}" for i in range(8)]
    for p in mine + aged:
        p.write_bytes(b"x")
    subprocess.run([WORKER, "--config", profile("rotate.toml"), "--frames"], input=b"pwd\n", capture_output=True, timeout=8, check=True)
    assert all(p.exists() for p in mine) and [p.exists() for p in aged] == [False] + [True] * 7
    old = [p for p in root.glob("cowrie.json.*") if p not in mine + aged]
    assert len(old) == 1 and old[0].stat().st_size == 36000000, old
    assert typed(log) == ["pwd"]

print("Hang-ups, multi-line commands, log failures, storage limits and rotation passed")
