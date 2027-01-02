# SPDX-License-Identifier: BSD-3-Clause
"""Compare synthetic scripts with Bash in a network-disabled Debian 13 container.

Run with a profile output directory and a disposable container name. Install
procps before disconnecting the container from its network.
"""
import argparse
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

from cmpshell import worker


def scripts():
    for utility in ("top -b -n 1", "ps aux", "free -k", "df /proc", "id", "uname -m"):
        for levels in (1, 3):
            line = r"""collect() { rows=$( { LC_ALL=C "$@" </dev/null 2>&1; printf '\nrc=%s\n' "$?"; } | { while IFS= read -r row; do case "$row" in rc=[0-9]) echo "$row" ;; esac; done; } ); case "$rows" in rc:*) return 2 ;; rc=0) echo pass ;; *) echo fail ;; esac; }; run() { for tag in first second; do if collect "$@"; then return 0; fi; done; return 1; }; run """ + utility
            for _ in range(levels):
                line = "sh -c " + shlex.quote(line)
            yield line + '; echo "result=$?"'
    for value, pattern in [
        ("Backup", "[bB]ack*"), ("v7", "[a-z][0-9]"), ("8", "[!0-9]"),
        ("x", "[!0-9]"), ("Z", "[A-Z]"), ("a2z", "*[0-9]?"),
        ("abc", "*[!a-c]*"), ("-", "[-a]"), ("foo", "[a-d]*|f[oO]*"),
        ("cache", "*[cC][hH][eE]"),
    ]:
        yield f'case "$(printf %s {value})" in {pattern}) echo hit ;; *) echo miss ;; esac'
    yield r"""case "$(printf 'one\n\ntwo')" in *two) echo ok ;; esac"""
    yield r"""for v in $(echo a b); do echo "$v"; done"""
    yield """[[ x == '[a-z]' ]] || echo literal"""
    yield """case x in '[a-z]') echo bad ;; *) echo literal ;; esac"""
    yield 'v=a9; echo "${v#[a-z]}" "${v%[0-9]}"'
    yield 'v=b32x; echo "${v##*[0-9]}" "${v%%[0-9]*}"'
    yield '[[ xyz == [a-z]* ]] && echo yes'
    yield '[[ abc != [!a]* ]] && echo yes'
    yield r"""r=$( { printf 'alpha\n42\n'; } | while read x; do case "$x" in [0-9]*) echo "$x" ;; esac; done ); echo "$r" """
    yield "id -q"
    yield "id --bad"
    yield 'f() { if [ "$1" -gt 0 ]; then f $(($1-1)); else echo done; fi; }; f 20'


def reference(args, mode, cases):
    flags = "-ic" if mode == "shell" else "-c"
    script = "export LC_ALL=C\n"
    for line in cases:
        script += f"bash --noprofile --norc {flags} {shlex.quote(line)} </dev/null 2>&1\nprintf '\\036%s\\037' $?\n"
    data = subprocess.check_output([args.docker, "exec", "-i", args.container, "bash"],
                                   input=script.encode(), timeout=60)
    for row in data.decode().split("\x1f")[:-1]:
        text, status = row.rsplit("\x1e", 1)
        yield "".join(s for s in text.splitlines(True) if "cannot set terminal process group" not in s
                      and "no job control in this shell" not in s), int(status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("container")
    parser.add_argument("--docker", default="docker")
    args = parser.parse_args()
    sensor = args.profile.resolve() / ("sensor.exe" if os.name == "nt" else "sensor")
    cases = list(scripts())
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        for mode in ("exec", "shell"):
            for i, (line, expected) in enumerate(zip(cases, reference(args, mode, cases), strict=True)):
                actual = worker(sensor, mode, line)
                if actual != expected:
                    print(mode, i, expected, actual)
                    failures += 1
            # Only send unbounded scripts to the simulator.
            for line in ("loop() { loop; }; loop", "while true; do :; done",
                         "fan() { fan & fan; }; fan"):
                text, status = worker(sensor, mode, line)
                assert status == 2 and not text, (line, status, text)
    print(2*len(cases), "comparisons,", failures, "differences")
    assert not failures


if __name__ == "__main__":
    main()
