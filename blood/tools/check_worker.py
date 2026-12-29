# SPDX-License-Identifier: BSD-3-Clause
"""Exercise the full-image Blood worker over stdin without network access."""
import json
import subprocess
import sys
import time


def exchange(proc, line):
    proc.stdin.write(line + "\n")
    proc.stdin.flush()
    data = []
    while True:
        row = proc.stdout.readline()
        assert row, f"worker closed after {line.split(' ')[0]}"
        frame = json.loads(row)
        if frame["kind"] == "end":
            return "".join(data), frame
        assert frame["kind"] == "data"
        data.append(frame["text"])


def check(worker):
    with subprocess.Popen([worker, "--frames"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True, encoding="utf8") as proc:
        for command, expected in [
            ("uname -n; cat /proc/sys/kernel/hostname", "lab\nlab\n"),
            ("ls -ld /tmp", "drwxrwxrwt"),
            ("ps aux", "sshd: guest@pts/0"),
            ("ps -ef", "systemd"),
            ("top -bn1 -p 1", "Tasks:   1 total,   0 running"),
            ("top -bn1 -u guest", "28104 guest"),
            ("top -bn1 -c | grep sshd", "sshd: g+"),
            ("top", "TIME+ COMMAND"),
            ("q", ""),
            ("cat /proc/self/comm", "cat\n"),
            ("for n in 1 2; do echo $((n+1)); done", "2\n3\n"),
            ("echo ok > check; cp check second; cat second", "ok\n"),
            ("cat absent 2>/dev/null; echo ok", "ok\n"),
            ("sh -c 'cd /tmp; pwd'; pwd", "/tmp\n/home/guest\n"),
            ("su -", "Password: "),
        ]:
            text, end = exchange(proc, command)
            assert expected in text and end["status"] == 0, (command, text[:150], end)
        assert end["hidden"]
        _, end = exchange(proc, "fixture-answer")
        assert not end["hidden"]
        assert exchange(proc, "whoami")[0] == "root\n"
        assert not exchange(proc, "exit")[1]["stop"]
        assert "fixture-answer" not in exchange(proc, "history")[0]
        assert exchange(proc, "whoami")[0] == "guest\n"
        for editor in ("nano", "vi", "vim"):
            assert exchange(proc, editor)[0] == "E558: Terminal entry not found in terminfo\n"
        start = time.monotonic()
        assert exchange(proc, "sleep 1")[1]["status"] == 0
        delay = time.monotonic() - start
        assert delay >= 0.95, delay
        assert exchange(proc, "exit")[1]["stop"]
        assert proc.wait(timeout=5) == 0
        print(f"worker checks passed, sleep 1 took {delay:.3f} s")


if __name__ == "__main__":
    check(sys.argv[1])
