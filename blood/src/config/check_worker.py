# SPDX-License-Identifier: BSD-3-Clause
"""Run from blood/ with the path to the local worker. No network."""
import json
from pathlib import Path
import subprocess
import sys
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
    assert all(set(e) == {"eventid", "sequence", "status"} for e in events)
    assert events[0]["eventid"] == "cowrie.session.connect"
    assert events[-1]["eventid"] == "cowrie.session.closed"
    assert [e["sequence"] for e in events if e["eventid"] == "cowrie.command.failed"] == [2, 4]
    assert b"abc" not in result.stderr
    profile.write_text(sample.replace("4096", "4097"))
    invalid = run(profile, b"pwd\n")
    assert invalid.returncode == 2 and not invalid.stdout
    print("worker configuration, framing and redaction passed")
