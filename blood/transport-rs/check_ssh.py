# SPDX-License-Identifier: BSD-3-Clause
"""Run from blood/ with bridge and worker paths. Uses only a temporary lab profile."""
from pathlib import Path
import hashlib
import json
import os
import struct
import statistics
import socket
from contextlib import ExitStack
import subprocess
import sys
import tempfile
import time
import threading

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path("tests").resolve()))
from probe import fixture

# Captured from openssh-server 1:10.0p1-7+deb13u4 on Debian 13 with its stock sshd_config.
DEBIAN_BANNER = b"SSH-2.0-OpenSSH_10.0p2 Debian-7+deb13u4"
CIPHERS = ("chacha20-poly1305@openssh.com,aes128-gcm@openssh.com,aes256-gcm@openssh.com,"
           "aes128-ctr,aes192-ctr,aes256-ctr")
MACS = ("umac-64-etm@openssh.com,umac-128-etm@openssh.com,"
        "hmac-sha2-256-etm@openssh.com,hmac-sha2-512-etm@openssh.com,hmac-sha1-etm@openssh.com,"
        "umac-64@openssh.com,umac-128@openssh.com,hmac-sha2-256,hmac-sha2-512,hmac-sha1")
DEBIAN_KEXINIT = [
    "mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com,"
    "curve25519-sha256,curve25519-sha256@libssh.org,ecdh-sha2-nistp256,ecdh-sha2-nistp384,"
    "ecdh-sha2-nistp521,ext-info-s,kex-strict-s-v00@openssh.com",
    "rsa-sha2-512,rsa-sha2-256,ecdsa-sha2-nistp256,ssh-ed25519",
    CIPHERS, CIPHERS, MACS, MACS, "none,zlib@openssh.com", "none,zlib@openssh.com", "", ""]


def server_hello(port):
    with socket.create_connection(("127.0.0.1", port), timeout=4) as conn:
        stream = conn.makefile("rb")
        banner = stream.readline()
        conn.sendall(b"SSH-2.0-OpenSSH_9.9\r\n")
        packet = stream.read(struct.unpack(">I", stream.read(4))[0])
        body = packet[18:len(packet) - packet[0]]
        lists = []
        for _ in range(10):
            size = struct.unpack(">I", body[:4])[0]
            lists.append(body[4:4+size].decode())
            body = body[4+size:]
        return banner, lists


with tempfile.TemporaryDirectory() as folder, fixture() as model:
    root = Path(folder)
    profile = root / "profile.toml"
    db = root / "userdb.txt"
    quarantine = root / "quarantine"
    quarantine.mkdir()
    playback = root / "tty"
    playback.mkdir()
    key = root / "lab_key"
    host_keys = [root / f"lab_key_{kind}" for kind in ("rsa", "ecdsa", "ed25519")]
    for path in host_keys:
        kind = path.name.rsplit("_", 1)[1]
        subprocess.run(["ssh-keygen", "-q", "-t", kind, "-N", "", "-f", path], check=True, timeout=30)
    key = host_keys[2]
    test_identity = root / "client_key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", test_identity], check=True, timeout=10)
    expected_fingerprint = subprocess.check_output(
        ["ssh-keygen", "-l", "-E", "sha256", "-f", str(test_identity) + ".pub"], text=True).split()[1]
    db.write_text("guest:x:fixture\n")
    address = "0.0.0.0" if "--lan" in sys.argv else "127.0.0.1"
    profile.write_text(Path("cowrie.toml").read_text().replace('address = "0.0.0.0"', f'address = "{address}"').replace("etc/userdb.txt", db.as_posix())
                       .replace('host_key = ""', 'host_key = "' + ",".join(k.as_posix() for k in host_keys) + '"')
                       .replace('tty_dir = ""', f'tty_dir = "{playback.as_posix()}"')
                       .replace('quarantine_dir = ""', f'quarantine_dir = "{quarantine.as_posix()}"')
                       .replace("enabled = false", "enabled = true", 1).replace("2322", "0")
                       .replace('backend = "disabled"', 'backend = "ollama"')
                       .replace('model = ""', 'model = "fixture"')
                       .replace("line_bytes = 4096", "line_bytes = 64")
                       .replace("port = 11434", f"port = {model.server_port}")
                       .replace("json_stderr = false", "json_stderr = true"))
    ask = root / "ask"
    ask.write_bytes(b"#!/bin/sh\necho fixture\n")
    ask.chmod(0o700)
    client = "C:/Program Files/Git/usr/bin/ssh.exe" if os.name == "nt" else "ssh"
    env = dict(os.environ, SSH_ASKPASS=ask.as_posix(), SSH_ASKPASS_REQUIRE="force", DISPLAY=":0")
    with tempfile.TemporaryFile(mode="w+") as audit, subprocess.Popen([sys.argv[1], sys.argv[2], profile], stdout=subprocess.PIPE,
                          stderr=audit, text=True) as bridge:
        try:
            port = int(bridge.stdout.readline())
            assert port > 1024 and port not in (2222, 22022)
            with ExitStack() as stack:
                for _ in range(4):
                    conn = stack.enter_context(socket.create_connection(("127.0.0.1", port), timeout=4))
                    assert conn.makefile("rb").readline().strip() == DEBIAN_BANNER
                with socket.create_connection(("127.0.0.1", port), timeout=4) as rejected:
                    try:
                        assert rejected.recv(100) == b""
                    except ConnectionResetError:
                        pass
            time.sleep(0.25)
            banner, lists = server_hello(port)
            assert banner == DEBIAN_BANNER + b"\r\n", banner
            assert lists == DEBIAN_KEXINIT, lists
            time.sleep(0.25)
            def ssh(method, *args, payload=b""):
                return subprocess.run([client, "-F", "/dev/null", "-p", str(port),
                    "-o", "StrictHostKeyChecking=accept-new", "-o", "UserKnownHostsFile="+(root/"hosts").as_posix(),
                    "-o", "NumberOfPasswordPrompts=1", "-o", "PreferredAuthentications="+method,
                    *args], input=payload, capture_output=True, env=env, timeout=12)
            assert ssh("password", "other@127.0.0.1", "pwd").returncode == 255
            methods = ssh("none", "-v", "guest@127.0.0.1", "pwd").stderr
            assert b"Authentications that can continue: publickey,password,keyboard-interactive" in methods, methods
            for kind in ("rsa-sha2-512", "ecdsa-sha2-nistp256", "ssh-ed25519"):
                keyed = ssh("password", "-o", "HostKeyAlgorithms=" + kind,
                            "-o", "HostKeyAlias=" + kind, "guest@127.0.0.1", "pwd")
                assert keyed.returncode == 0, (kind, keyed)
            for option in ("KexAlgorithms=ecdh-sha2-nistp256", "KexAlgorithms=ecdh-sha2-nistp521", "Compression=yes"):
                keyed = ssh("password", "-o", option, "guest@127.0.0.1", "pwd")
                assert keyed.returncode == 0 and keyed.stdout == b"/home/guest\n", (option, keyed)
            for cipher in ("aes128-gcm@openssh.com", "aes256-ctr"):
                keyed = ssh("password", "-c", cipher, "guest@127.0.0.1", "pwd")
                assert keyed.returncode == 0, (cipher, keyed)
            lan = "127.0.0.1"
            if "--lan" in sys.argv:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
                    route.connect(("192.0.2.1", 9))  # Picks a route. Sends nothing.
                    lan = route.getsockname()[0]
                assert not lan.startswith("127."), "this check needs a network interface"
            keyed = ssh("password", "guest@" + lan, "pwd")
            assert keyed.returncode == 0 and keyed.stdout == b"/home/guest\n", keyed
            typed = ssh("password", "-tt", "guest@127.0.0.1", payload=b"whoamx\x7fi\rexit\r")
            assert b"guest@svr04:~$ whoamx\x08 \x08i\r\nguest\r\nguest@svr04:~$ exit\r\n" in typed.stdout, typed
            stdin_case = ssh("password", "-tt", "guest@127.0.0.1", payload=b"sort\rb\ra\r\x04pwd\rexit\r")
            assert b"a\r\nb\r\nguest@svr04:~$ pwd\r\n/home/guest\r\n" in stdin_case.stdout, stdin_case
            changed = ssh("password", "-tt", "guest@127.0.0.1", payload=b"cd /tmp\rpwd\rexit\r")
            assert b"guest@svr04:/tmp$ pwd\r\n/tmp\r\n" in changed.stdout, changed
            rejected_key = ssh("publickey", "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
                               "-i", test_identity.as_posix(), "guest@127.0.0.1", "pwd")
            assert rejected_key.returncode == 255, rejected_key
            target_port = 49153 if port == 49152 else 49152
            denied = ssh("password", "-W", f"127.0.0.1:{target_port}", "guest@127.0.0.1")
            assert denied.returncode != 0
            assert Path(str(key) + ".pub").read_text().split()[1] in (root / "hosts").read_text()
            settings = ssh("password", "-o", "SetEnv=LC_CTYPE=C TEST_MARKER=private-marker",
                           "guest@127.0.0.1", "pwd")
            assert settings.returncode == 0, settings
            supported = subprocess.check_output([client, "-Q", "kex"], text=True).splitlines()
            tested = []
            for algorithm in ("mlkem768x25519-sha256", "sntrup761x25519-sha512",
                              "sntrup761x25519-sha512@openssh.com", "curve25519-sha256"):
                if algorithm in supported:
                    negotiated = ssh("password", "-o", "KexAlgorithms=" + algorithm,
                                     "guest@127.0.0.1", "pwd")
                    assert negotiated.returncode == 0 and negotiated.stdout == b"/home/guest\n", negotiated
                    tested.append(algorithm)
                    print("Negotiated", algorithm)
            exact = ssh("password", "guest@127.0.0.1", "echo " + "a"*59)
            assert exact.returncode == 0 and exact.stdout == b"a"*59 + b"\n", exact
            over = ssh("password", "guest@127.0.0.1", "echo " + "b"*60)
            assert over.returncode == 2 and b"b"*8 not in over.stdout, over
            over = ssh("password", "-tt", "guest@127.0.0.1", payload=b"x"*64+b"\x01y\x15pwd\r\x04")
            assert over.returncode != 0 and b"/home/guest" not in over.stdout, over
            elapsed = []
            for method in ["password"] * 5 + ["keyboard-interactive"]:
                start = time.perf_counter()
                result = ssh(method, "guest@127.0.0.1", "pwd")
                elapsed.append((time.perf_counter()-start)*1000)
                assert result.returncode == 0 and result.stdout == b"/home/guest\n", result
            result = ssh("password", "-tt", "guest@127.0.0.1", payload=b"discard-command\x03discard\x15\x17wrong\xce\xb1 \t\x17whoam\xce\xb1\x7fi\x1b[H\x1b[C\xce\xb1\x1b[D\x1b[3~\x1b[F\x02\x04i\rexit\r")
            assert b"^C\r\nguest@svr04:~$ " in result.stdout and b"guest\r\n" in result.stdout, result
            edited = ssh("password", "-tt", "guest@127.0.0.1",
                         payload=b"\x10pwd\rwhami\x01\x06\x06\x1b[A\x1b[Bo\x0c\r\x10\r\x04")
            assert edited.returncode == 0, edited
            assert edited.stdout.count(b"\x1b[2K") >= 4, edited
            assert b"\r\x1b[2Kguest@svr04:~$ pwd\x1b7\x1b8" in edited.stdout
            assert b"\r\x1b[2Kguest@svr04:~$ wh\x1b7ami\x1b8" in edited.stdout
            assert b"\r\x1b[2Kguest@svr04:~$ who\x1b7ami\x1b8" in edited.stdout
            assert edited.stdout.count(b"\r\nguest\r\n") == 2, edited
            for payload, status in [(b"\x04", 0), (b"false\r\x04", 1), (b"discard\x03\x04", 130)]:
                closed = ssh("password", "-tt", "guest@127.0.0.1", payload=payload)
                assert closed.returncode == status, closed
            assert not model.seen
            result = ssh("password", "guest@127.0.0.1", "fixture-command")
            assert result.returncode == 0 and result.stdout == "\u03b1b\n".encode(), result
            assert len(model.seen) == 1
            for flags in ([], ["-O"]):
                payload = bytes(range(256)) * 160 + bytes([len(flags)])
                (root / "payload").write_bytes(payload)
                scp = str(Path(client).with_name("scp.exe")) if os.name == "nt" else "scp"
                result = subprocess.run([scp, *flags, "-F", "/dev/null", "-P", str(port),
                    "-o", "StrictHostKeyChecking=yes", "-o", "UserKnownHostsFile="+(root/"hosts").as_posix(),
                    "-o", "PreferredAuthentications=password", "payload", "guest@127.0.0.1:/ignored"],
                    cwd=root, capture_output=True, env=env, timeout=15)
                assert (quarantine / hashlib.sha256(payload).hexdigest()).read_bytes() == payload
                assert result.returncode == 0, result
            # Echo and erase without growing the command line or uploading a file.
            pairs = 550_000
            for mac in (name for name in MACS.split(",") if name.startswith("umac-")):
                transfer = ssh("password", "-tt", "-c", "aes128-ctr", "-m", mac,
                               "guest@127.0.0.1", payload=b"x\x7f" * pairs + b"exit\r")
                assert transfer.returncode == 0, (mac, transfer.stderr)
                assert b"x\x08 \x08" * pairs in transfer.stdout, (mac, len(transfer.stdout))
                print(mac, "verified PTY input/output bytes", pairs * 2, pairs * 4)
            prompts = []
            for _ in range(5):
                start = time.perf_counter()
                with subprocess.Popen([client, "-F", "/dev/null", "-T", "-p", str(port),
                     "-o", "StrictHostKeyChecking=yes", "-o", "UserKnownHostsFile="+(root/"hosts").as_posix(),
                     "-o", "PreferredAuthentications=password", "guest@127.0.0.1"],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env) as shell:
                    timer = threading.Timer(10, shell.kill)
                    timer.start()
                    try:
                        assert shell.stdout.read(len(b"guest@svr04:~$ ")) == b"guest@svr04:~$ "
                        prompts.append((time.perf_counter()-start)*1000)
                        shell.communicate(b"exit\n", timeout=5)
                    finally:
                        timer.cancel()
            print("SSH launch to prompt median ms", statistics.median(prompts))
            print("serial exec connections/s", 5000 / sum(elapsed[:5]))
            if os.name == "nt":
                rss = subprocess.check_output(["powershell", "-NoProfile", "-Command",
                    f"(Get-Process -Id {bridge.pid}).WorkingSet64"])
                print("bridge working set bytes", int(rss))
            print("password SSH process through pwd median ms", statistics.median(elapsed[:5]))
        finally:
            time.sleep(0.3)
            bridge.terminate()
            bridge.wait(timeout=5)
            audit.seek(0)
            events = audit.read()
            rows = [json.loads(line) for line in events.splitlines()]
            logins = {(r["eventid"][13:], r["username"], r["password"]) for r in rows if r["eventid"].startswith("cowrie.login.")}
            assert ("failed", "other", "fixture") in logins and ("success", "guest", "fixture") in logins, logins
            assert any(r["eventid"] == "cowrie.command.input" and r["input"] == "fixture-command" for r in rows)
            assert any(r["eventid"] == "cowrie.command.input" and r["input"].startswith("echo " + "b"*50) for r in rows)
            offers = [r for r in rows if r["eventid"] == "cowrie.client.kex"]
            assert offers and len(offers) == len({r["session"] for r in offers})
            for algorithm in tested:
                assert any(r["kexAlgs"][0] == algorithm for r in offers), algorithm
            for offer in offers:
                canonical = ";".join(",".join(offer[k]) for k in ("kexAlgs", "encCS", "macCS", "compCS"))
                assert canonical == offer["hasshAlgorithms"] and offer["keyAlgs"]
                assert hashlib.md5(canonical.encode(), usedforsecurity=False).hexdigest() == offer["hassh"]
            assert any(r["eventid"] == "cowrie.client.fingerprint" and r["fingerprint"] == expected_fingerprint for r in rows)
            assert Path(str(test_identity) + ".pub").read_text().split()[1] not in events
            assert any(r["eventid"] == "cowrie.client.version" and r["version"].startswith("SSH-") for r in rows)
            assert any(r["eventid"] == "cowrie.session.params" and r["arch"] == "linux-x64-lsb" for r in rows)
            assert any(r["eventid"] == "cowrie.client.size" for r in rows)
            assert any(r["eventid"] == "cowrie.direct-tcpip.request" and r["dst_port"] == target_port
                       and r["dst_ip"] == "127.0.0.1" and r["orig_ip"] for r in rows)
            assert any(r["eventid"] == "cowrie.client.var" and r["name"] == "LC_CTYPE"
                       and r["value"] == "C" for r in rows)
            assert any(r["name"] == "TEST_MARKER" and r["value"] == "[redacted]" for r in rows)
            assert "private-marker" not in events
            assert {r["src_ip"] for r in rows} == {"127.0.0.1", lan} and all(r["src_port"] > 0 for r in rows)
            assert any(r["eventid"] == "cowrie.login.success" and r["src_ip"] == r["dst_ip"] == lan for r in rows)
            assert all(r["dst_port"] == port for r in rows if r["eventid"] != "cowrie.direct-tcpip.request")
            for event in rows:
                if event["eventid"] == "cowrie.session.file_upload":
                    assert (quarantine / event["shasum"]).stat().st_size == event["size"] == 40961
            assert all(r["protocol"] == "ssh" for r in rows)
            assert {r["session"] for r in rows if r["eventid"] == "cowrie.session.closed"} == {
                r["session"] for r in rows if r["eventid"] == "cowrie.session.connect"}
            assert sum(r["eventid"] == "cowrie.session.file_upload" for r in rows) == 2
            assert "cowrie.session.closed" in events
            recordings = []
            for path in playback.glob("*.tty"):
                lifecycle = [r for r in rows if r["ttylog"] == path.name]
                assert [r["eventid"] for r in lifecycle] == ["cowrie.log.open", "cowrie.log.closed"], lifecycle
                assert all(r["session"] == path.stem for r in lifecycle)
                raw = path.read_bytes()
                assert lifecycle[1]["size"] == len(raw)
                ops = []
                output = bytearray()
                while raw:
                    op, _, size, direction, _, _ = struct.unpack_from("<6I", raw)
                    ops.append(op)
                    if op == 3:
                        assert direction == 2
                        output.extend(raw[24:24+size])
                    raw = raw[24+size:]
                assert ops[0] == 1 and ops[-1] == 2
                assert b"\x1b[2K" not in output
                recordings.append(bytes(output))
            assert b"/home/guest\n" in recordings
            assert "\u03b1b\n".encode() in recordings
            assert any(b"guest@svr04:~$ whoami\r\nguest\r\n" in out for out in recordings)
        assert "cowrie.login.success" in events and "cowrie.login.failed" in events
