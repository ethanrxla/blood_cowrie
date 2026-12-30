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
                       .replace('address = "0.0.0.0"', 'address = "127.0.0.1"')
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
                sock.sendall(bytes([255, 250, 39, 0, 0]) + b"LANG\x01C" + bytes([255, 240]))
                sock.sendall(b"guest\r\nfixture\r\n")
                until(b"guest@svr04:~$ ")
                sock.sendall(b"discard-this-partial-command")
                sock.sendall(b"\x03")
                assert until(b"guest@svr04:~$ ") == b"^C\r\nguest@svr04:~$ "
                sock.sendall(b"discard\x15\x17wrong\xce\xb1 \t\x17pw\xce")
                sock.sendall(b"\xb1\x7fd\x01\x1b[")
                sock.sendall(b"C\xce\xb1\x1b[D\x1b[3~\x05\x02\x04d\r\n")
                assert until(b"guest@svr04:~$ ") == b"/home/guest\r\nguest@svr04:~$ "
                # Recall pwd, restore a draft with a suffix and redraw before submission.
                sock.sendall(b"whami\x01\x06\x06\x1b[")
                sock.sendall(b"A")
                assert until(b"\x1b8") == b"\r\x1b[2Kguest@svr04:~$ pwd\x1b7\x1b8"
                sock.sendall(b"\x1b[B")
                assert until(b"\x1b8") == b"\r\x1b[2Kguest@svr04:~$ wh\x1b7ami\x1b8"
                sock.sendall(b"o\x0c")
                assert until(b"\x1b8") == b"\r\x1b[2Kguest@svr04:~$ who\x1b7ami\x1b8"
                sock.sendall(b"\r\n")
                assert until(b"guest@svr04:~$ ") == b"guest\r\nguest@svr04:~$ "
                sock.sendall(b"\x10")
                assert until(b"\x1b8") == b"\r\x1b[2Kguest@svr04:~$ whoami\x1b7\x1b8"
                sock.sendall(b"\x03")
                assert until(b"guest@svr04:~$ ") == b"^C\r\nguest@svr04:~$ "
                assert not model.seen
                sock.sendall(b"cat\r\nstdin line\r\n\x04")
                assert until(b"guest@svr04:~$ ") == b"stdin line\r\nguest@svr04:~$ "
                sock.sendall(b"busybox echo hello\r\n")
                assert until(b"guest@svr04:~$ ") == b"hello\r\nguest@svr04:~$ "
                sock.sendall(b"fixture-command\r\n")
                first = until("\u03b1".encode())
                received = time.perf_counter_ns()
                transcript = first + until(b"guest@svr04:~$ ")
                assert received < model.final_send, "Telnet buffered model output"
                assert transcript == "\u03b1b\r\nguest@svr04:~$ ".encode(), transcript
                sock.sendall(b"fail-request now\r\n")
                assert b"bash: fork: Cannot allocate memory\r\n" in until(b"guest@svr04:~$ ")
                sock.sendall(b"pwd\r\n")
                assert b"/home/guest\r\n" in until(b"guest@svr04:~$ ")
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
        assert any(e["eventid"] == "cowrie.client.var" and e["name"] == "LANG" and e["value"] == "C" for e in rows)
        assert any(e["eventid"] == "cowrie.session.input" and e["realm"] == "cat" and e["input"] == "stdin line" for e in rows)
        assert not any(e["eventid"] == "cowrie.command.input" and e["input"] == "stdin line" for e in rows)
        assert any(e["eventid"] == "cowrie.command.success" and e["input"] == "echo hello" for e in rows)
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


if "--lan" not in sys.argv:
    print("Telnet loopback passed")
    sys.exit(0)


def lan_address():
    """This machine's own LAN address. A UDP connect picks a route and sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe_socket:
        probe_socket.connect(("192.0.2.1", 9))
        return probe_socket.getsockname()[0]


# Open listener: real source address, idle visitors don't block others, caps hold and recover.
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    profile, db, log = root / "open.toml", root / "userdb.txt", root / "events.json"
    db.write_text("guest:x:fixture\n")
    text = (Path("cowrie.toml").read_text().replace("etc/userdb.txt", db.as_posix())
            .replace("[telnet]\nenabled = false", "[telnet]\nenabled = true")
            .replace('json_file = ""', f'json_file = "{log.as_posix()}"')
            .replace("max_connections = 16", "max_connections = 3").replace("per_ip = 4", "per_ip = 2")
            .replace("port = 2323", "port = 0"))
    assert '[telnet]\nenabled = true\naddress = "0.0.0.0"' in text
    profile.write_text(text)
    lan = lan_address()
    assert not lan.startswith("127."), "this check needs a network interface"
    with subprocess.Popen([sys.argv[1], "--config", profile, "--telnet"], stdout=subprocess.PIPE) as server:
        try:
            port = int(server.stdout.readline())

            def visit(host):
                sock = socket.create_connection((host, port), timeout=3)
                try:
                    return sock, sock.recv(100)
                except ConnectionError:
                    return sock, b""

            idle, hello = visit("127.0.0.1")
            assert hello == b"login: "
            outside, hello = visit(lan)
            assert hello == b"login: ", "an idle visitor blocked the next one"
            outside.sendall(b"guest\r\nfixture\r\npwd\r\nexit\r\n")
            data = bytearray()
            while chunk := outside.recv(1024):
                data.extend(chunk)
            assert b"/home/guest\r\n" in data, data
            outside.close()
            second, hello = visit("127.0.0.1")
            assert hello == b"login: "
            refused, hello = visit("127.0.0.1")
            assert hello == b"", "per-address cap ignored"
            refused.close()
            other, hello = visit(lan)
            assert hello == b"login: ", "a full address blocked another one"
            for sock in (idle, second, other):
                sock.close()
            time.sleep(0.5)
            again, hello = visit("127.0.0.1")
            assert hello == b"login: ", "slot was not released"
            again.close()
        finally:
            server.kill()
            server.wait()
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    won = [r for r in rows if r["eventid"] == "cowrie.login.success"]
    assert [(r["src_ip"], r["dst_port"]) for r in won] == [(lan, port)], won
    assert {r["src_ip"] for r in rows} == {"127.0.0.1", lan}

print("Telnet login, negotiation, Ctrl-C, command, idle timeout, reconnect, streaming, fallback playback, open listener and caps passed")
