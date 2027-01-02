# SPDX-License-Identifier: BSD-3-Clause
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from command_tree import build, normalize
from image import listing_stamp


class TreeTests(unittest.TestCase):
    def test_masks(self):
        self.assertEqual(normalize("echo secret_name 15 https://example.org/a 2001:db8::1"),
                         "echo <id> <number> <url> <address>")
        self.assertEqual(normalize("echo 42 | cat"), "echo <number> | cat")

    def test_sessions(self):
        def row(i, cmd, address=1):
            return json.dumps(dict(eventid="cowrie.command.input", session=str(i),
                                   src_ip=f"192.0.2.{address}", input=cmd)) + "\n"

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data = "".join(row(i, "pwd") for i in range(10))
            data += row(10, "echo secret") + row(11, "echo other", 2)
            (folder / "1.jsonl").write_text(data + "bad\n[]\n")
            (folder / "2.jsonl").write_text(row(10, "ls") + row(11, "cat", 2))
            report = build(folder)
            self.assertEqual(report, build(folder))
            first, second = report["tree"]
            self.assertEqual((first["addresses"], second["sessions"]), (2, 10))
            self.assertEqual([n["command"] for n in first["next"]], ["cat", "ls"])
            self.assertEqual(report["counts"]["invalid"], 2)
            self.assertNotIn("secret", json.dumps(report))
            self.assertNotIn("192.0.2.", json.dumps(report))

    def test_dates(self):
        now = datetime(2027, 1, 1, 6, 43, tzinfo=timezone.utc).timestamp()
        old = datetime(2024, 6, 12, tzinfo=timezone.utc).timestamp()
        self.assertEqual(listing_stamp(now, now), "Jan  1 06:43")
        self.assertEqual(listing_stamp(old, now), "Jun 12  2024")


if __name__ == "__main__":
    unittest.main()
