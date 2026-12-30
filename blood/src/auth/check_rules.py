# SPDX-License-Identifier: BSD-3-Clause
"""Compare the local worker's supported byte patterns with Python re.search."""
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as directory:
    db = Path(directory) / "rules.txt"
    profile = Path(directory) / "worker.toml"
    profile.write_text(Path("cowrie.toml").read_text().replace("etc/userdb.txt", db.as_posix()))

    def decision(value):
        run = subprocess.run([sys.argv[1], "--config", profile, "--auth"],
                             input=json.dumps({"user": "lab", "password": value}).encode(),
                             capture_output=True, timeout=5)
        assert run.returncode in (0, 1), run
        return run.returncode == 0

    checks = 0
    for pattern in (r"^a(b|c)+$", r"^([a-z]+|guest)[0-9]{2,3}$", r"^\w+\d?$",
                    r"[^A-C]\s", r"^a.*c$", r"^(ab){2}$", r"^x\.y$", r"^(a?)*$", r"\A\w+\Z",
                    r"\babc\b", r"\Bbc", r"^[\x41-\x5a]+", r"^(?!abc)\w+$", r"a(?=b)c?",
                    r"(?=([a-z]+)[0-9])\w+", r"^[^\x20]+$", r"(?<=a)b", r"(?<!a)b",
                    r"(?<=ab|xy)c", r"(?<=\w{2})\d", r"(a)\1", r"^([a-z]+)\1$",
                    r"^(a|ab)\1$", r"^(a)?b\1$", r"^(?P<word>\w+)-(?P=word)$",
                    r"^([a-z])([0-9])\2\1$", r"^([a-z])+\1$", r"^()\1$",
                    r"^(?=(ab))\1", r"^(a)(?!\1)b", r"(?<=(a))\1", r"(?<!(a))b\1",
                    r"^(?P<x>a)(?=(?P=x))", r"(?<!b)(a)\1", r"^(a)(?=b+)\1",
                    r"^(?!([ab])\1)[ab]+$", r"^(?=(a+))\1$", r"^(?=(a+?))\1$",
                    r"^(?=(a|ab))\1$", r"^(?=(ab|a))\1$", r"^(?=(a+))\1a$",
                    r"^(?=(ab|a)+)\1$", r"^(?=((a|ab)+))\1$", r"^(?=((ab|a)+?))\1$",
                    r"(a)(?<=\1)b", r"(a)(?<!\1)b", r"(?P<t>ab)(?<=(?P=t))a",
                    r"(a)+(?<=\1)b", r"(a|b)(?<=\1)b", r"(ab)(?<=\1|xy)a",
                    r"^(?=(a?))\1b$", r"^(?=(a??))\1b$",
                    r"^\141[\142-\144]{,2}$", r"^\101{,}$", r"^\141{,0}$", r"^\141{,1}b$",
                    r"^\141{,2}?b", r"^[\141-\172]+\061", r"(a)\141", r"\040$"):
        for flag in ("", "i"):
            db.write_text(f"/^lab$/:x:!/{pattern}/{flag}\n*:x:*\n")
            regex = re.compile(pattern.encode(), re.I if flag else 0)
            for value in ("abc", "aBc", "ROOT42", "z ", "abab", "x.y", "A", "", "aa", "aA", "b", "abc-ABC", "a11a", "aba", "abb", "ab", "aaa", "aab", "aaab", "abaaba"):
                assert decision(value) == (regex.search(value.encode()) is None), (pattern, flag, value)
                checks += 1
    for invalid in ("[", "a{5,1}", "(?<=a+)", r"(a)\2", r"(?<=(a)\1)b", r"(a+)(?<=\1)b", r"(?<=(?P<x>a)(?P=x))", r"\400", r"[\8]"):
        db.write_text(f"lab:x:!/{invalid}/\n*:x:*\n")
        assert not decision("other")
    print(checks, "Python byte-regex comparisons and 9 refusal cases passed")
