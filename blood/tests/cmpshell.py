# SPDX-License-Identifier: BSD-3-Clause
"""Compare trusted synthetic probes to disposable Debian. Run from blood/."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess

CASES = Path(__file__).with_name("shell-probes.txt").read_text().splitlines()


def reference(docker, mode, cases=CASES):
    shell = "exec -a -bash /bin/bash --noprofile --norc -ic" if mode == "shell" else "exec -a bash /bin/bash -c"
    script = "cd /root\nexport SHELL=/bin/bash LC_ALL=C\n"
    for line in cases:
        script += f"({shell} {shlex.quote(line)}) </dev/null 2>&1\nprintf '\\036%s\\037' $?\n"
    result = subprocess.run([docker, "run", "--rm", "--network=none", "-i", "debian:13-slim", "bash"],
                            input=script.encode(), stdout=subprocess.PIPE, check=True, timeout=90)
    rows = result.stdout.decode().split("\x1f")
    assert len(rows) == len(cases) + 1, result.stdout[:150]
    for row in rows[:-1]:
        out, status = row.rsplit("\x1e", 1)
        if mode == "shell":
            out = "".join(s for s in out.splitlines(True)
                          if "cannot set terminal process group" not in s and "no job control in this shell" not in s)
        yield out, int(status)


def worker(sensor, mode, line):
    env = dict(os.environ, COWRIE_BRIDGE_ID="10001", COWRIE_PEER="127.0.0.1", COWRIE_PEER_PORT="41000",
               COWRIE_LOCAL_IP="127.0.0.1", COWRIE_LOCAL_PORT="3022", COWRIE_SHELL_USER="root",
               COWRIE_SHELL_MODE=mode)
    p = subprocess.run([sensor, "--frames"], env=env, input=line + "\n", text=True, capture_output=True, timeout=15)
    out = ""
    for row in p.stdout.splitlines():
        frame = json.loads(row)
        if isinstance(frame, dict):
            out += frame.get("text", "")
            if frame.get("kind") == "end":
                return out, frame["status"]
    raise RuntimeError((line, p.returncode, p.stderr[:200]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sensor")
    parser.add_argument("--docker", default="docker")
    args = parser.parse_args()
    for mode in ("exec", "shell"):
        bad = 0
        for line, expected in zip(CASES, reference(args.docker, mode), strict=True):
            actual = worker(args.sensor, mode, line)
            if actual != expected:
                bad += 1
                print(mode, line, repr(actual)[:130], repr(expected)[:130])
        print(mode, len(CASES) - bad, "of", len(CASES), "matched")
