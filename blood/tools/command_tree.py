# SPDX-License-Identifier: BSD-3-Clause
"""Aggregate local Cowrie JSONL. No command text leaves the parser."""
import argparse
from collections import Counter, defaultdict
from ipaddress import ip_address
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

# Fixed vocabulary only. Never preserve free-form arguments, even short ones.
COMMANDS = set("""
echo printf cat pwd cd ls date true false sh bash sudo uname id whoami
seq readlink realpath md5sum sha256sum sha1sum dd time perl dig head tail
wc tr cut grep sed awk sort uniq rev paste test touch mkdir sleep ps top
free uptime hostname arch nproc df du file stat which env export exit
curl wget python python3 busybox chmod rm apt apt-get systemctl service
""".split())
FLAGS = set("-a -l -la -al -n -c -f -r -w -s -e -h -v -i -u --version".split())
OPS = {"|", ";", "&&", "||"}
TOKEN = re.compile(r"""[a-zA-Z]+://[^\s;|&]+|&&?|\|\|?|;|[^\s;|&]+""")


def normalize(text):
    result = []
    for match in TOKEN.finditer(text[:4096]):
        word = match.group().strip("'\"")
        name = word.rsplit("/", 1)[-1]
        if word in OPS or word in FLAGS:
            label = word
        elif "://" in word:
            label = "<url>"
        elif name in COMMANDS and word in (name, "/bin/"+name, "/usr/bin/"+name):
            label = word
        elif word.lstrip("+-").isdecimal():
            label = "<number>"
        else:
            try:
                ip_address(word)
                label = "<address>"
            except ValueError:
                label = "<id>"
        result.append(label)
        if len(result) == 48:
            result.append("<more>")
            break
    return " ".join(result)


def build(folder):
    sessions = defaultdict(list)
    counts = Counter()
    for path in sorted(folder.glob("*.jsonl")):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as stream:
            while line := stream.readline(1048577):
                if len(line) > 1048576:
                    while line and not line.endswith(b"\n"):
                        line = stream.readline(1048577)
                    counts["invalid"] += 1
                    continue
                try:
                    event = json.loads(line)
                    if not isinstance(event, dict):
                        raise ValueError
                    if event.get("eventid") != "cowrie.command.input":
                        continue
                    sensor = event.get("sensor", "")
                    session, address, text = (event[k] for k in ("session", "src_ip", "input"))
                    if not all(isinstance(v, str) for v in (sensor, session, address, text)):
                        raise ValueError
                    if not session or not text.strip():
                        raise ValueError
                    key = (str(ip_address(address)), sensor, session)
                except (ValueError, KeyError, RecursionError):
                    counts["invalid"] += 1
                    continue
                if len(sessions[key]) >= 128:
                    counts["truncated"] += 1
                    continue
                sessions[key].append(normalize(text))
                counts["commands"] += 1

    tree = {}
    coverage = defaultdict(set)
    for (address, _, _), sequence in sessions.items():
        children = tree
        for command in sequence:
            node = children.setdefault(command, [0, set(), {}])
            node[0] += 1
            node[1].add(address)
            children = node[2]
            for word in command.split():
                name = word.rsplit("/", 1)[-1]
                if name in COMMANDS:
                    coverage[name].add(address)

    def ranked(children):
        return [dict(command=name, sessions=n, addresses=len(sources), next=ranked(branch))
                for name, (n, sources, branch) in sorted(
                    children.items(), key=lambda item: (-len(item[1][1]), item[0]))]

    return dict(counts=dict(counts), sessions=len(sessions), tree=ranked(tree),
                coverage={k: len(v) for k, v in sorted(coverage.items())})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("events", type=Path)
    folder = parser.parse_args().events.resolve(strict=True)
    if not folder.is_dir() or not any(folder.glob("*.jsonl")):
        parser.error("expected a directory of JSONL files")
    report = build(folder)
    dest = folder.parent / "command-tree.json"
    with NamedTemporaryFile("w", dir=folder.parent, delete=False) as output:
        json.dump(report, output)
    Path(output.name).replace(dest)
    print(report["sessions"], "sessions", report["counts"])
