"""Compare paths and invalid-option diagnostics against local, isolated Debian."""
import os
import re
import shlex
import subprocess
from inventory import PATHS

# Bare commands can inspect the container's devices or start a service. Only
# run argument parsing in the reference for these checks.
script = """set -eu
export LC_ALL=C
grep -q '^13' /etc/debian_version
for tool in """ + shlex.join(list(PATHS)) + r"""; do
    path=$(command -v "$tool") || continue
    status=0
    msg=$("$tool" --bad-option </dev/null 2>&1) || status=$?
    printf '%s\t%s\t%s\t%s\n' "$tool" "$path" "$status" "$(printf '%s' "$msg" | head -1)"
done
"""


def compare(exchange):
    reference = subprocess.check_output([os.environ.get("DOCKER", "docker"), "run", "--rm",
        "--network", "none", "--read-only", "--cap-drop=ALL", "--pull=never",
        "debian:13-slim", "sh", "-c", script], text=True)
    rows = reference.splitlines()
    assert rows
    for row in rows:
        name, path, status, first = row.split("\t", 3)
        assert PATHS[name] == path, row
        text, end = exchange(name+" --bad-option")
        # apt emits a colored Error: heading, apt-cache uses E:.
        first = re.sub(r"\x1b\[[0-9;]*m", "", first).replace("Error: ", "E: ")
        assert end["status"] == int(status) and text.splitlines()[0] == first, (row, text, end)
    print(f"{len(rows)} Debian paths, error statuses and first diagnostic lines matched")
