# SPDX-License-Identifier: BSD-3-Clause
"""Run from blood/ with the path to the local worker. No network."""
import json
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import struct
import tempfile


def run(profile, payload):
    return subprocess.run(
        [sys.argv[1], "--config", str(profile), "--frames"],
        input=payload, capture_output=True, timeout=5,
    )


with tempfile.TemporaryDirectory() as directory:
    profile = Path(directory) / "worker.toml"
    sample = Path("cowrie.toml").read_text()
    default = run("cowrie.toml", b"pwd\n")
    assert default.returncode == 0 and default.stderr == b""
    profile.write_text(sample.replace("4096", "8").replace("json_stderr = false", "json_stderr = true"))
    result = run(profile, b"echo abc\r\n" + b"x" * 17000 + b"\npwd\n\xff")
    assert result.returncode == 2, result
    frames = [json.loads(row) for row in result.stdout.splitlines()]
    assert [f["status"] for f in frames if f["kind"] == "end"] == [0, 2, 0, 2], frames
    events = [json.loads(row) for row in result.stderr.splitlines()]
    assert all(set(e) == {"eventid", "sequence", "status", "protocol", "timestamp", "session",
                          "src_ip", "src_port", "dst_ip", "dst_port", "size", "url", "outfile", "shasum", "duration", "width", "height", "version", "arch",
                          "command", "option_byte", "option_name", "duration_ms", "sensor", "message", "fingerprint", "ttylog",
                          "orig_ip", "orig_port", "name", "value", "hassh", "hasshAlgorithms",
                          "username_bytes", "password_bytes", "username_truncated", "password_truncated",
                          "username", "password", "cve", "realm", "input", "kexAlgs", "keyAlgs", "encCS", "macCS", "compCS", "langCS", "messagenum", "datalen", "kexalg"} for e in events)
    assert len({e["session"] for e in events}) == 1
    assert all(e["protocol"] == "stdio" and e["timestamp"].endswith("Z") for e in events)
    assert events[0]["eventid"] == "cowrie.session.connect"
    assert events[-1]["eventid"] == "cowrie.session.closed"
    assert [e["sequence"] for e in events if e["eventid"] == "cowrie.command.failed"] == [2, 4]
    typed = [e for e in events if e["eventid"] == "cowrie.command.input"]
    assert typed[0]["input"] == "echo abc" and typed[0]["message"] == "CMD: echo abc", typed
    assert typed[2]["input"] == "pwd" and typed[3]["input"] == "\\xff", typed
    failed = [e for e in events if e["eventid"] == "cowrie.command.failed"]
    assert failed[1]["input"] == "\\xff", failed
    profile.write_text(sample.replace('tty_dir = ""', f'tty_dir = "{Path(directory).as_posix()}"'))
    result = run(profile, b"pwd\n")
    assert result.returncode == 0, result
    raw = next(Path(directory).glob("*.tty")).read_bytes()
    records = []
    while raw:
        op, reserved, size, direction, sec, usec = struct.unpack_from("<6I", raw)
        assert not reserved and sec > 0 and usec < 1000000
        records.append((op, direction, raw[24:24+size]))
        raw = raw[24+size:]
    assert records == [(1, 0, b""), (3, 2, b"/home/guest\n"), (2, 0, b"")], records
    profile.write_text(profile.read_text().replace("json_stderr = false", "json_stderr = true"))
    for session, tail in enumerate((b"", b"T", b'T"partial', b"E{\n", b"W1 bad\n", b"?", b"Kbad\n"), 100):
        env = dict(os.environ, COWRIE_BRIDGE_ID=str(session), COWRIE_PEER="127.0.0.1", COWRIE_LOCAL_IP="127.0.0.1",
                   COWRIE_PEER_PORT="43112", COWRIE_LOCAL_PORT="43113")
        result = subprocess.run([sys.argv[1], "--config", str(profile), "--transport-events"],
                                env=env, input=b'T"ok"\n' + tail, capture_output=True, timeout=5)
        assert result.returncode == int(bool(tail)), result
        rows = [json.loads(row) for row in result.stderr.splitlines()]
        assert [row["eventid"] for row in rows] == [
            "cowrie.session.connect", "cowrie.log.open", "cowrie.log.closed", "cowrie.session.closed"
        ], rows
        assert rows[-1]["status"] == result.returncode
        recording = (Path(directory) / f"{session}.tty").read_bytes()
        assert rows[-2]["size"] == len(recording) == 74
        assert struct.unpack_from("<6I", recording, 50)[:4] == (2, 0, 0, 0)
    result = subprocess.run([sys.argv[1], "--config", str(profile), "--transport-events"],
                            env=env, input=b"M6\nU34\n", capture_output=True, timeout=5, check=True)
    malformed = json.loads(result.stderr.splitlines()[1])
    assert malformed["eventid"] == "cowrie.client.malformed_packet"
    assert malformed["messagenum"] == 20 and malformed["datalen"] == 6 and "data" not in malformed
    unexpected = json.loads(result.stderr.splitlines()[2])
    assert unexpected["eventid"] == "cowrie.client.kex_unexpected"
    assert unexpected["messagenum"] == 34 and unexpected["kexalg"] == ""
    logfile = Path(directory) / "sessions.jsonl"
    profile.write_text(sample.replace('json_file = ""', f'json_file = "{logfile.as_posix()}"')
                       .replace('sensor_name = "blood-cowrie"', 'sensor_name = "test-sensor"'))
    with ThreadPoolExecutor(max_workers=4) as pool:
        runs = list(pool.map(lambda _: run(profile, b"echo private-marker\n"), range(12)))
    assert all(not r.stderr and r.returncode == 0 for r in runs)
    rows = [json.loads(row) for row in logfile.read_bytes().splitlines()]
    assert len(rows) == 36 and sum(row["input"] == "echo private-marker" for row in rows) == 12
    assert all(row["sensor"] == "test-sensor" for row in rows)
    assert sum(r["eventid"] == "cowrie.session.closed" for r in rows) == 12
    profile.write_text(sample.replace('json_file = ""', f'json_file = "{logfile.as_posix()}/bad"'))
    fallback = run(profile, b"pwd\n")
    assert fallback.returncode == 0 and b"JSON log append failed" in fallback.stderr
    assert b"cowrie.session.closed" in fallback.stderr
    spool = Path(directory) / "queue"
    spool.mkdir()
    profile.write_text(sample.replace("[discord]\nenabled = false", "[discord]\nenabled = true")
                       .replace('spool = ""', f'spool = "{spool.as_posix()}"'))
    assert run(profile, b"echo private-marker\n").returncode == 0
    pending = list(spool.glob("*.pending"))
    assert len(pending) == 3
    alerts = [json.loads(f.read_bytes()) for f in pending]
    assert any(a["input"] == "echo private-marker" for a in alerts), alerts
    assert {a["eventid"] for a in alerts} == {"cowrie.session.connect", "cowrie.command.input", "cowrie.session.closed"}
    offline = subprocess.run([sys.argv[1], "--config", str(profile), "--discord"],
                             env={k:v for k,v in os.environ.items() if k.upper() != "COWRIE_DISCORD_WEBHOOK"},
                             timeout=5)
    assert offline.returncode == 2 and all(f.exists() for f in pending)
    state = Path(directory) / "state.json"
    profile.write_text(sample.replace('"UserDB"', '"AuthRandom"').replace('"2,5,10"', '"2,2,10"')
                       .replace('auth_state = ""', f'auth_state = "{state.as_posix()}"'))
    for value, code in [("first", 1), ("first", 1), ("second", 0), ("third", 1), ("second", 0)]:
        auth = subprocess.run([sys.argv[1], "--config", str(profile), "--auth"],
                              input=json.dumps(dict(user="guest", password=value)).encode(),
                              capture_output=True, timeout=5)
        assert auth.returncode == code, (code, auth)
    assert "second" not in state.read_text()
    # Attempted credentials are Cowrie's core record: login.success and login.failed carry both.
    db = Path(directory) / "users.txt"
    db.write_text("root:x:toor\n")
    profile.write_text(sample.replace("etc/userdb.txt", db.as_posix())
                       .replace("json_stderr = false", "json_stderr = true"))
    for user, value, code, name in [("root", "toor", 0, "success"), ("admin", "p\n\u00e9\\", 1, "failed")]:
        auth = subprocess.run([sys.argv[1], "--config", str(profile), "--auth"],
                              input=json.dumps(dict(user=user, password=value)).encode(),
                              capture_output=True, timeout=5)
        assert auth.returncode == code, auth
        event = json.loads(auth.stderr)
        shown = value if code == 0 else "p\\x0a\\xc3\\xa9\\\\"
        assert event["eventid"] == "cowrie.login." + name
        assert event["username"] == user and event["password"] == shown, event
        tail = "succeeded" if code == 0 else "failed"
        assert event["message"] == f"login attempt [{user}/{shown}] {tail}", event
    profile.write_text(sample.replace('"UserDB"', '"AuthRandom"').replace('"2,5,10"', '"2,2,10"')
                       .replace('auth_state = ""', f'auth_state = "{state.as_posix()}"'))
    # Use only synthetic worker metadata, without opening alternate endpoints.
    for address, value, code in [("127.0.0.2", "different", 1), ("127.0.0.3", "second", 0),
                                 ("127.0.0.2", "next", 0), ("127.0.0.1", "second", 0)]:
        peer_env = dict(os.environ, COWRIE_BRIDGE_ID="123", COWRIE_PEER=address, COWRIE_LOCAL_IP="127.0.0.1",
                        COWRIE_PEER_PORT="41000", COWRIE_LOCAL_PORT="2322")
        auth = subprocess.run([sys.argv[1], "--config", str(profile), "--auth"], env=peer_env,
                              input=json.dumps(dict(user="guest", password=value)).encode(),
                              capture_output=True, timeout=5)
        assert auth.returncode == code, (code, auth)
    assert len(json.loads(state.read_text())["peers"]) == 3
    profile.write_text(sample.replace("4096", "32769"))
    invalid = run(profile, b"pwd\n")
    assert invalid.returncode == 2 and not invalid.stdout
    print("worker configuration, framing, credentials and command logging passed")


with tempfile.TemporaryDirectory() as directory:
    profile = Path(directory) / "events.toml"
    profile.write_text(sample.replace("json_stderr = false", "json_stderr = true")
                       .replace('quarantine_dir = ""', f'quarantine_dir = "{Path(directory).as_posix()}"'))
    result = run(profile, b"wget http://127.0.0.1:0/blocked\necho demo:fixture | chpasswd\n")
    events = [json.loads(row) for row in result.stderr.splitlines()]
    assert any(e["eventid"] == "cowrie.session.file_download.failed" and
               e["url"] == "http://127.0.0.1:0/blocked" for e in events), events
    assert any(e["eventid"] == "cowrie.command.chpasswd" and e["username"] == "demo" for e in events)
    assert not any(e["eventid"] == "cowrie.session.file_download" for e in events)


env = dict(os.environ, COWRIE_BRIDGE_ID="42", COWRIE_PEER="127.0.0.1", COWRIE_LOCAL_IP="127.0.0.1",
           COWRIE_PEER_PORT="43112", COWRIE_LOCAL_PORT="43113", COWRIE_SHELL_USER="guest",
           COWRIE_SHELL_MODE="exec")
result = subprocess.run([sys.argv[1], "--frames"], input=b"cd /tmp; pwd\npwd\n", env=env,
                        capture_output=True, timeout=5, check=True)
frames = [json.loads(row) for row in result.stdout.splitlines()]
assert frames[0] == "guest@lab:~$ "
assert [f["text"] for f in frames[1:] if f["kind"] == "data"] == ["/tmp\n", "/home/guest\n"]
assert all(f["reusable"] for f in frames[1:] if f["kind"] == "end")


with tempfile.TemporaryDirectory() as directory:
    profile = Path(directory) / "command-events.toml"
    profile.write_text(sample.replace("json_stderr = false", "json_stderr = true"))
    result = run(profile, b"false\nno-such-command arg; true\nbusybox echo ok\n")
    events = [json.loads(row) for row in result.stderr.splitlines()]
    assert [(e["sequence"], e["input"]) for e in events if e["eventid"] == "cowrie.command.failed"] == [
        (2, "no-such-command arg")]
    assert any(e["eventid"] == "cowrie.command.success" and e["input"] == "echo ok" for e in events)
