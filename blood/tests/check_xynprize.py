# SPDX-License-Identifier: BSD-3-Clause
"""Check a disposable SSH exercise against Xynprize's actual normalizer."""

import argparse
import json
import runpy
from collections import Counter
from pathlib import Path


def check(normalizer: Path, log: Path) -> list[dict]:
    normalize = runpy.run_path(str(normalizer))["cowrie_event"]
    events = []
    tools = set()
    with log.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            raw = line.rstrip("\r\n")
            event = normalize("test-decoy", raw)
            assert event is not None, f"agent rejected line {number}"
            record = json.loads(raw)
            assert event["session_id"] == record["session"]
            assert event["protocol"] == "ssh"
            assert event["source_ip"] == record["src_ip"]
            assert event["source_port"] == record["src_port"]
            assert event["destination_port"] == record["dst_port"]
            data = event["metadata"]
            if record["eventid"] == "cowrie.session.file_download":
                assert event["event_type"] == "file_transfer"
                assert data["outcome"] == "blocked" and "shasum" not in data
                assert data["url"] and data["tool"] in {"wget", "curl"}
                assert data["args"] and isinstance(record["args"], list)
                tools.add(data["tool"])
            if record["eventid"] == "cowrie.session.file_upload":
                assert event["event_type"] == "file_transfer"
                assert len(data["shasum"]) == 64 and data["filename"]
                assert 0 <= data["size"] <= 10 * 1024 * 1024
                assert not record.get("outfile")
            events.append(event)
    counts = Counter(event["event_type"] for event in events)
    assert {"connection", "login_success", "command", "session_closed"} <= counts.keys()
    assert tools == {"wget", "curl"}
    print(f"Xynprize accepted {len(events)} records: {dict(counts)}")
    return events


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("normalizer", type=Path, help="agent/xynprize_agent/normalize.py")
    parser.add_argument("log", type=Path, help="exercise log (cowrie.json)")
    args = parser.parse_args()
    check(args.normalizer, args.log)
