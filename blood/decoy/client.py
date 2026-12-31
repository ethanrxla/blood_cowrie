# SPDX-License-Identifier: BSD-3-Clause
"""Loopback client in a separate container sharing only the decoy's network namespace."""
import json
import socket
import statistics
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import paramiko

assert {name for _, name in socket.if_nameindex()} == {"lo"}
assert not Path("/proc/net/route").read_text().splitlines()[1:]


def connect(password):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect("127.0.0.1", 2322, username="root", password=password, timeout=10,
                   banner_timeout=12, auth_timeout=12, allow_agent=False, look_for_keys=False)
    return client


def read_prompt(channel):
    data = b""
    while not data.endswith(b"# "):
        chunk = channel.recv(65536)
        assert chunk and len(data) < 256 * 1024, data[-200:]
        data += chunk
    return data


def command(channel, text):
    channel.sendall(text.encode() + b"\r")
    return read_prompt(channel).replace(b"\r", b"")


def exercise():
    from relay import ShellRelay

    def answer(payload):
        requests.append(payload)
        if payload["command"] == "fixturecmd status":
            return {"source": "model", "output": "fixture reply"}
        return {"source": "fallback", "output": None}

    requests = []
    relay = ShellRelay("/lab", answer)
    relay.sync({"decoy"})
    try:
        try:
            connect("denied").close()
            raise AssertionError("wrong password accepted")
        except paramiko.AuthenticationException:
            pass
        with connect("fixture") as client, socket.socket() as trap:
            transport = client.get_transport()
            assert transport.remote_version == "SSH-2.0-OpenSSH_9.8 Lab"
            trap.bind(("127.0.0.1", 18080))
            trap.listen()
            trap.settimeout(0.3)
            ch = client.invoke_shell()
            ch.settimeout(35)
            assert b"root@node-lab" in read_prompt(ch)
            assert b"node-lab\n" in command(ch, "hostname")
            assert b"sample-data\n" in command(ch, "cat /opt/demo/info")
            for path in ("/config/userdb.txt", "/state/ssh_host_ed25519_key", "/log/cowrie.json"):
                assert b"No such file or directory" in command(ch, f"cat {path}")
            assert b"fixture reply\n" in command(ch, "fixturecmd status")
            assert b"command not found" in command(ch, "noanswer")
            assert len(requests) == 2 and requests[0]["username"] == "root", requests
            assert requests[0]["cwd"] == "/root" and requests[0]["decoy_id"] == "decoy"
            assert requests[1]["history"][0]["command"] == "fixturecmd status"
            for cmd in ["wget -O /tmp/script.sh http://127.0.0.1:18080/script.sh",
                        "curl -L https://127.0.0.1:18080/test"]:
                assert b"Network is unreachable" in command(ch, cmd)
            assert len(requests) == 2
            try:
                trap.accept()
                raise AssertionError("decoy attempted a download")
            except TimeoutError:
                pass
            relay.close()
            assert b"bash: fixturecmd: command not found" in command(ch, "fixturecmd status")
            command(ch, "echo changed > /opt/demo/info")
            assert b"changed\n" in command(ch, "cat /opt/demo/info")
            ch.close()
        with connect("fixture") as client:
            assert client.exec_command("cat /opt/demo/info")[1].read() == b"sample-data\n"
        with connect("fixture") as client, client.open_sftp() as sftp:
            with sftp.open("/tmp/demo.txt", "wb") as f:
                f.write(b"fixture")
            # The first write beyond 10 MiB must fail. The incomplete upload
            # must not produce a file or an extra successful transfer event.
            chunk = bytes(32768)
            with sftp.open("/tmp/oversize", "wb") as f:
                for _ in range(320):
                    f.write(chunk)
                try:
                    f.write(chunk)
                except OSError:
                    pass
                else:
                    raise AssertionError("SFTP accepted more than 10 MiB")
    finally:
        relay.close()
    print("Identity, authentication, relay, fallback, no fetch, session isolation and SFTP passed")


def benchmark():
    with ExitStack() as stack:
        channels = []
        for count in (1, 20):
            while len(channels) < count:
                client = stack.enter_context(connect("fixture"))
                channel = client.invoke_shell()
                channel.settimeout(20)
                read_prompt(channel)
                channels.append(channel)
            elapsed = []
            for i in range(41):
                start = time.perf_counter_ns()
                output = command(channels[i % count], "whoami")
                if i:
                    elapsed.append((time.perf_counter_ns() - start) / 1e6)
                assert b"root\n" in output, output
            assert all(not c.closed for c in channels)
            print(json.dumps({"sessions": count, "median_ms": round(statistics.median(elapsed), 3),
                              "p95_ms": round(sorted(elapsed)[37], 3)}), flush=True)
            input()  # Keep this exact session count until Docker stats returns.


if sys.argv[1] == "ready":
    for _ in range(120):
        table = Path("/proc/net/tcp").read_text().splitlines()[1:]
        ports = [int(row.split()[1].split(":")[1], 16) for row in table if row.split()[3] == "0A"]
        if 2322 in ports:
            break
        time.sleep(0.5)
    else:
        raise TimeoutError(f"SSH did not start on 2322, listening ports {ports}")
elif sys.argv[1] == "key":
    with connect("fixture") as client:
        print(client.get_transport().get_remote_server_key().get_base64())
elif sys.argv[1] == "exercise":
    exercise()
else:
    benchmark()
