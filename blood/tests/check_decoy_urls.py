# SPDX-License-Identifier: BSD-3-Clause
"""Verify blocked transfer destinations using the Xynprize ingest normalizer."""

import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


A = "http://127.0.0.1:18080/a"
B = "https://127.0.0.1:18080/b"
CASES = [
    (f"curl --max-time 5 {A}", [A]),
    (f"curl --connect-timeout 2 {B}", [B]),
    (f"curl --max-time=5 --retry 4 --connect-timeout=2 {A}", [A]),
    (f"curl -fsSLm 5 -A agent -o /tmp/out {A}", [A]),
    (f"curl -m5 -sLo/tmp/out -H 'X-Example: test' {B}", [B]),
    (f"curl -sXPOST --data {B} --url {A}", [A]),
    (f"curl --url={A} --proxy {B} --url {B}", [A, B]),
    (f"curl {A} -d {B} -o result {A} --next -m2 {B}", [A, A, B]),
    (f"curl --retry-delay 3 --resolve test:80:127.0.0.1 -- {A} {B}", [A, B]),
    (f"curl --header 'Location: {B}' -x{B} {A} --referer {B}", [A]),
    ("curl --url 127.0.0.1/plain", ["http://127.0.0.1/plain"]),
    ("curl --max-time 5 --connect-timeout 2 -o result", []),
    (f"wget --user-agent demo {A}", [A]),
    (f"wget -Udemo -qO- --timeout=3 --tries 2 {B}", [B]),
    (f"wget -qT 5 -t2 -O /tmp/out {A} {B}", [A, B]),
    (f"wget -qO /tmp/out --header 'Referer: {B}' {A} -P /tmp", [A]),
    (f"wget --connect-timeout 2 --read-timeout=6 --waitretry 1 {A}", [A]),
    (f"wget {A} --post-data {B} --referer={A} {B} --output-document=-", [A, B]),
    (f"wget -H -nv -- {A} {B}", [A, B]),
    ("wget --tries 2 --user-agent fixture -O-", []),
]


def check(worker, normalizer, root):
    normalize = runpy.run_path(normalizer)["cowrie_event"]
    profile, log = root / "worker.toml", root / "cowrie.json"
    profile.write_text(f'''[limits]
line_bytes=4096
[output]
json_stderr=false
xynprize=true
omit_empty=true
json_file="{log}"
''')
    env = dict(os.environ, COWRIE_BRIDGE_ID="123", COWRIE_SHELL_USER="guest",
               COWRIE_SHELL_MODE="exec", COWRIE_PEER="127.0.0.1",
               COWRIE_LOCAL_IP="127.0.0.1", COWRIE_PEER_PORT="50001", COWRIE_LOCAL_PORT="2322")
    subprocess.run([worker, "--config", profile, "--frames"], env=env, check=True,
                   input="".join(cmd + "\n" for cmd, _ in CASES), text=True,
                   stdout=subprocess.DEVNULL, timeout=20)
    actual = [[] for _ in CASES]
    commands = []
    for line in log.read_text().splitlines():
        row = json.loads(line)
        event = normalize("local", line)
        assert event is not None, row["eventid"]
        if row["eventid"] == "cowrie.command.input":
            commands.append(row["input"])
        elif event["event_type"] == "file_transfer":
            data = event["metadata"]
            assert data["outcome"] == "blocked" and "shasum" not in data
            assert data["tool"] == commands[-1].split()[0]
            assert json.loads(data["args"]) == row["args"]
            actual[len(commands)-1].append(data["url"])
    assert commands == [cmd for cmd, _ in CASES], commands
    errors = [(cmd, expected, got) for (cmd, expected), got in zip(CASES, actual) if expected != got]
    assert not errors, errors
    print(f"Passed {len(CASES)} commands and {sum(map(len, actual))} normalized destinations")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        check(*sys.argv[1:], Path(directory))
