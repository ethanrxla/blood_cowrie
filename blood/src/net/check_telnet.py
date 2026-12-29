# SPDX-License-Identifier: BSD-3-Clause
"""Run from blood/ with the worker path."""
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import struct

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path("tests").resolve()))
from probe import fixture

with tempfile.TemporaryDirectory() as folder, fixture() as model:
    root = Path(folder)
    profile = root / "local.toml"
    db = root / "userdb.txt"
    db.write_text("guest:x:fixture\n")
    sample = Path("cowrie.toml").read_text()
    for mode in ("--telnet", "--ssh-settings"):
        assert subprocess.run([sys.argv[1], "--config", "cowrie.toml", mode], timeout=3).returncode == 2
    profile.write_text(sample.replace("etc/userdb.txt", db.as_posix())
                       .replace("[telnet]\nenabled = false", "[telnet]\nenabled = true")
                       .replace('backend = "disabled"', 'backend = "ollama"')
                       .replace('model = ""', 'model = "fixture"')
                       .replace('port = 11434', f'port = {model.server_port}')
                       .replace('tty_dir = ""', f'tty_dir = "{root.as_posix()}"')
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
            assert not model.seen
            with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
                def until(marker):
                    data = bytearray()
                    while marker not in data:
                        chunk = sock.recv(1024)
                        assert chunk, data
                        data.extend(chunk)
                    return bytes(data)

                until(b"login: ")
                sock.sendall(b"guest\r\nfixture\r\n")
                until(b"$ ")
                sock.sendall(b"fixture-command\r\n")
                first = until("\u03b1".encode())
                received = time.perf_counter_ns()
                transcript = first + until(b"$ ")
                assert received < model.final_send, "Telnet buffered model output"
                assert transcript == "\u03b1b\r\n$ ".encode(), transcript
                sock.sendall(b"fail-request now\r\n")
                assert b"local model unavailable\r\n" in until(b"$ ")
                sock.sendall(b"pwd\r\n")
                assert b"/home/guest\r\n" in until(b"$ ")
                sock.sendall(b"exit\r\n")
                assert sock.recv(1) == b""
            assert len(model.seen) == 2
            assert "Command: fixture-command" in model.seen[1]["prompt"]
            output = bytearray()
            for recording in root.glob("*.tty"):
                raw = recording.read_bytes()
                while raw:
                    op, _, size, direction, _, _ = struct.unpack_from("<6I", raw)
                    if op == 3 and direction == 2:
                        output.extend(raw[24:24+size])
                    raw = raw[24+size:]
            assert "\u03b1b\r\n".encode() in output and b"fixture" not in output
        finally:
            server.terminate()
            server.wait(timeout=5)
print("Telnet login, negotiation, command, idle timeout, reconnect, streaming, fallback and playback passed")
