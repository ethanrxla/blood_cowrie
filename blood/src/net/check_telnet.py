# SPDX-License-Identifier: BSD-3-Clause
"""Run from blood/ with the worker path."""
from pathlib import Path
import socket
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    profile = root / "local.toml"
    db = root / "userdb.txt"
    db.write_text("guest:x:fixture\n")
    sample = Path("cowrie.toml").read_text()
    for mode in ("--telnet", "--ssh-settings"):
        assert subprocess.run([sys.argv[1], "--config", "cowrie.toml", mode], timeout=3).returncode == 2
    profile.write_text(sample.replace("etc/userdb.txt", db.as_posix())
                       .replace("[telnet]\nenabled = false", "[telnet]\nenabled = true")
                       .replace("port = 2323", "port = 0").replace("idle_timeout = 180", "idle_timeout = 1"))
    with subprocess.Popen([sys.argv[1], "--config", profile, "--telnet"], stdout=subprocess.PIPE) as server:
        try:
            port = int(server.stdout.readline())
            for password in (b"wrong", b"fixture", b"fixture"):
                with socket.create_connection(("127.0.0.1", port), timeout=4) as sock:
                    assert sock.recv(100) == b"login: "
                    sock.sendall(b"\xff\xfd\x01guest\r")
                    sock.sendall(b"\n" + password + b"\r\npwd\r\n")
                    data = bytearray()
                    while chunk := sock.recv(1024):
                        data.extend(chunk)
                    assert password not in data
                    if password == b"wrong":
                        assert b"Login incorrect" in data and b"/home" not in data, data
                    else:
                        assert b"/home/guest\r\n" in data, data
        finally:
            server.terminate()
            server.wait(timeout=5)
print("Telnet login, negotiation, command, idle timeout and reconnect passed")
