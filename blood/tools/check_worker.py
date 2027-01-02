# SPDX-License-Identifier: BSD-3-Clause
"""Exercise the full-image Blood worker over stdin without network access."""
import base64
import io
import json
import tarfile
import zipfile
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


def check_archives(proc):
    def load(name, data):
        encoded = base64.b64encode(data.getvalue()).decode()
        assert exchange(proc, f"echo {encoded} | base64 -d > {name}")[1]["status"] == 0

    content = b"never executed"
    data = io.BytesIO()
    with tarfile.open(mode="w:gz", fileobj=data) as archive:
        entry = tarfile.TarInfo("nested/tool")
        entry.mode = 0o755
        entry.size = len(content)
        archive.addfile(entry, io.BytesIO(content))
    load("demo.tgz", data)
    assert exchange(proc, "tar xvf demo.tgz")[0] == "nested/tool\n"
    listing = exchange(proc, "ls -l nested/tool")[0]
    assert listing.startswith("-rwxr-xr-x") and " 14 " in listing, listing
    assert exchange(proc, "cat nested/tool")[0] == ""
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("folder/", b"")
        archive.writestr("folder/sample", content)
    load("demo.zip", data)
    assert "inflating: folder/sample" in exchange(proc, "unzip demo")[0]
    assert exchange(proc, "ls -ld folder")[0].startswith("drwxr-xr-x")
    assert " 14 " in exchange(proc, "ls -l folder/sample")[0]
    assert exchange(proc, "echo replacement > demo.tgz; tar xf demo.tgz")[1]["status"] == 2


def check(worker):
    with subprocess.Popen([worker, "--frames"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True, encoding="utf8") as proc:
        pid = exchange(proc, "echo $$")[0].strip()
        assert pid.isdecimal()
        for command, expected in [
            ("uname -n; cat /proc/sys/kernel/hostname", "lab\nlab\n"),
            ("ls -ld /tmp", "drwxrwxrwt"),
            ("ps aux", "sshd: guest@pts/0"),
            ("ps -ef", "systemd"),
            ("top -bn1 -p 1", "Tasks:   1 total,   0 running"),
            ("top -bn1 -u guest", f"{pid} guest"),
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
        assert exchange(proc, "pidof cron")[0] == "414\n"
        assert exchange(proc, "cat /proc/414/comm")[0] == "cron\n"
        assert exchange(proc, "pkill -0 cron; pgrep -x cron")[0] == "414\n"
        assert exchange(proc, "kill -TERM 414")[1]["status"] == 0
        assert exchange(proc, "pgrep -x cron")[1]["status"] == 1
        assert exchange(proc, "cat /proc/414/comm")[1]["status"] == 1
        assert "cron" not in exchange(proc, "ps -e")[0]
        assert "Tasks:   0 total" in exchange(proc, "top -bn1 -p 414")[0]
        assert not exchange(proc, "exit")[1]["stop"]
        assert "fixture-answer" not in exchange(proc, "history")[0]
        assert exchange(proc, "whoami")[0] == "guest\n"
        for editor in ("nano", "vi", "vim"):
            assert exchange(proc, editor)[0] == "E558: Terminal entry not found in terminfo\n"
        text, end = exchange(proc, "read -p 'name? ' x")
        assert text == "name? " and end["waiting"] and not end["hidden"]
        _, end = exchange(proc, "input text")
        assert not end["waiting"] and exchange(proc, 'echo "$x"')[0] == "input text\n"
        assert exchange(proc, "adduser example")[1]["hidden"]
        assert exchange(proc, "fixture")[1]["hidden"]
        _, end = exchange(proc, "fixture")
        assert end["waiting"] and not end["hidden"]
        for _ in range(11):
            exchange(proc, "field")
        assert "Deleting user" in exchange(proc, "yes")[0]
        assert not exchange(proc, "no")[1]["waiting"]
        assert exchange(proc, "cat <<'END' > document")[1]["waiting"]
        assert exchange(proc, "literal $USER; echo other")[1]["waiting"]
        assert not exchange(proc, "END")[1]["waiting"]
        assert exchange(proc, "cat document")[0] == "literal $USER; echo other\n"
        assert "literal $USER" not in exchange(proc, "history")[0]
        assert exchange(proc, "read x && echo $x")[1]["waiting"]
        assert exchange(proc, "response")[0] == "response\n"
        assert exchange(proc, "if true; then")[1]["waiting"]
        assert exchange(proc, "echo continued")[1]["waiting"]
        assert exchange(proc, "fi")[0] == "continued\n"
        assert "ESTABLISHED" in exchange(proc, "netstat -an")[0]
        assert "Permission denied" in exchange(proc, "iptables -L")[0]
        assert "NOERROR" in exchange(proc, "dig sensor.invalid")[0]
        check_archives(proc)
        start = time.monotonic()
        assert exchange(proc, "sleep 1")[1]["status"] == 0
        delay = time.monotonic() - start
        assert delay >= 0.95, delay
        assert exchange(proc, "exit")[1]["stop"]
        assert proc.wait(timeout=5) == 0
        print(f"worker checks passed, sleep 1 took {delay:.3f} s")


if __name__ == "__main__":
    check(sys.argv[1])
