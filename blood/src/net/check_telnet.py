# SPDX-License-Identifier: BSD-3-Clause
"""Run from blood/ with the worker path."""
from pathlib import Path
import json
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
                       .replace("json_stderr = false", "json_stderr = true")
                       .replace('backend = "disabled"', 'backend = "ollama"')
                       .replace('model = ""', 'model = "fixture"')
                       .replace('port = 11434', f'port = {model.server_port}')
                       .replace('tty_dir = ""', f'tty_dir = "{root.as_posix()}"')
                       .replace("port = 2323", "port = 0").replace("idle_timeout = 180", "idle_timeout = 1"))
    with tempfile.TemporaryFile(mode="w+") as audit, subprocess.Popen([sys.argv[1], "--config", profile, "--telnet"], stdout=subprocess.PIPE, stderr=audit) as server:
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
            with socket.create_connection(("127.0.0.1", port), timeout=4) as sock:
                assert sock.recv(100) == b"login: "
                sock.sendall(bytes([255, 251, 31]))
                assert sock.makefile("rb").read(3) == bytes([255, 253, 31])
                sock.sendall(bytes([255, 250, 31, 0, 120, 0, 35, 255, 240]))
                sock.sendall(bytes([255, 250, 31, 1, 255, 240]))
                assert sock.recv(1) == b""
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
                sock.sendall(b"discard-this-partial-command")
                sock.sendall(b"\x03")
                assert until(b"$ ") == b"^C\r\n$ "
                sock.sendall(b"discard\x15\x17wrong\xce\xb1 \t\x17pw\xce")
                sock.sendall(b"\xb1\x7fd\x01\x1b[")
                sock.sendall(b"C\xce\xb1\x1b[D\x1b[3~\x05\x02\x04d\r\n")
                assert until(b"$ ") == b"/home/guest\r\n$ "
                # Recall pwd, restore a draft with a suffix and redraw before submission.
                sock.sendall(b"whami\x01\x06\x06\x1b[")
                sock.sendall(b"A")
                assert until(b"\x1b8") == b"\r\x1b[2K$ pwd\x1b7\x1b8"
                sock.sendall(b"\x1b[B")
                assert until(b"\x1b8") == b"\r\x1b[2K$ wh\x1b7ami\x1b8"
                sock.sendall(b"o\x0c")
                assert until(b"\x1b8") == b"\r\x1b[2K$ who\x1b7ami\x1b8"
                sock.sendall(b"\r\n")
                assert until(b"$ ") == b"guest\r\n$ "
                sock.sendall(b"\x10")
                assert until(b"\x1b8") == b"\r\x1b[2K$ whoami\x1b7\x1b8"
                sock.sendall(b"\x03")
                assert until(b"$ ") == b"^C\r\n$ "
                assert not model.seen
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
            assert all("discard-this" not in req["prompt"] for req in model.seen)
            assert "Command: fixture-command" in model.seen[1]["prompt"]
            output = bytearray()
            for recording in root.glob("*.tty"):
                raw = recording.read_bytes()
                while raw:
                    op, _, size, direction, _, _ = struct.unpack_from("<6I", raw)
                    if op == 3 and direction == 2:
                        output.extend(raw[24:24+size])
                    raw = raw[24+size:]
            assert b"\x1b[2K" not in output and b"whoami" not in output
            assert "\u03b1b\r\n".encode() in output and b"fixture" not in output
        finally:
            server.terminate()
            server.wait(timeout=5)
        audit.seek(0)
        rows = [json.loads(row) for row in audit]
        assert any(e["eventid"] == "cowrie.telnet.option" and e["command"] == "WILL"
                   and e["option_name"] == "NAWS" and e["option_byte"] == 31 for e in rows)
        assert any(e["eventid"] == "cowrie.client.size" and (e["width"], e["height"]) == (120, 35) for e in rows)
        assert any(e["eventid"] == "cowrie.telnet.error" for e in rows)
        logins = [(e["eventid"][13:], e["username"], e["password"]) for e in rows if e["eventid"].startswith("cowrie.login.")]
        assert logins[0] == ("failed", "guest", "wrong") and ("success", "guest", "fixture") in logins, logins
        assert any(e["eventid"] == "cowrie.command.input" and e["input"] == "fixture-command" for e in rows)
        closed = [e for e in rows if e["eventid"] == "cowrie.log.closed"]
        assert len(closed) == 5
        for event in closed:
            assert (root / event["ttylog"]).stat().st_size == event["size"]
        assert any(e["eventid"] == "cowrie.session.closed" and e["duration_ms"] >= 950 for e in rows)
print("Telnet login, negotiation, Ctrl-C, command, idle timeout, reconnect, streaming, fallback and playback passed")
