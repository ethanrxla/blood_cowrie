# SPDX-License-Identifier: BSD-3-Clause
"""Compare only handwritten examples. Local counts can change order, never code."""
import argparse
import json
from pathlib import Path
import shlex

from cmpshell import reference, worker

EXAMPLES = {
    "seq": ["seq 3", "seq -w 8 11", "seq -s , 2 4", "seq -s: 3", "seq 4 -2 0"],
    "readlink": ["readlink /bin/sh", "readlink -f /bin/sh", "readlink -m /tmp/missing/item",
                 "readlink -e /tmp/absent-thing", "readlink -n /bin/sh"],
    "echo": ["echo 'two words'", 'echo "blue sky"', "echo -n sample", "echo $(printf hello)"],
    "printf": ["printf '%s\\n' 'a b'", "printf 'one\\ntwo\\n' | head -n 1"],
    "md5sum": ["printf abc | md5sum", "echo data | md5sum"],
    "sha256sum": ["printf abc | sha256sum", "echo data | sha256sum"],
    "cat": ["echo hello | cat", "printf sample | cat -n"],
    "wc": ["printf abc | wc -c", "echo hello | wc -l"],
    "cd": ["cd /tmp && pwd", "cd / && pwd"],
    "false": ["v=$(false); echo $?", "echo $(cat /tmp/absent-thing)", "v=$(false)"],
    "true": ["true && echo yes", "false; echo $?"],
    "dd": ["printf abc | dd bs=1 count=2 status=none"],
    "perl": ["perl -e 'print 2+3'"],
}


def cases(coverage):
    for name in sorted(EXAMPLES, key=lambda k: (-coverage.get(k, 0), k)):
        for line in EXAMPLES[name]:
            yield line
            yield "sh -c " + shlex.quote(line)
            yield "bash -c " + shlex.quote(line)
            yield "true && " + line
            yield line + "; echo done"
            if line.startswith(name + " ") and name not in {"cd", "perl"}:
                yield "/usr/bin/" + line


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sensor", type=Path)
    parser.add_argument("--tree", type=Path)
    parser.add_argument("--docker", default="docker")
    args = parser.parse_args()
    coverage = json.loads(args.tree.read_text())["coverage"] if args.tree else {}
    lines = list(cases(coverage))[:240]
    mismatches = 0
    for line, expected in zip(lines, reference(args.docker, "exec", lines), strict=True):
        actual = worker(str(args.sensor.resolve()), "exec", line)
        if actual != expected:
            print(line, repr(actual)[:100], repr(expected)[:100])
            mismatches += 1
    print(len(lines) - mismatches, "of", len(lines), "matched")
    # Debian slim omits sudo. Check simulated wrappers separately.
    for line in ("seq -s: 3", "readlink -n /bin/sh", "echo 'two words'"):
        expected = worker(str(args.sensor.resolve()), "exec", line)
        for prefix in ("sudo ", "sudo -n "):
            if worker(str(args.sensor.resolve()), "exec", prefix + line) != expected:
                print("wrapper mismatch", prefix + line)
                mismatches += 1
    raise SystemExit(bool(mismatches))
