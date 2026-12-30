# SPDX-License-Identifier: BSD-3-Clause
"""Files added with --honeyfs get their own size, owner, date and access in the image."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools/image.py"

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    seed = {
        "etc/passwd": "root:x:0:0:root:/root:/bin/bash\npi:x:1000:1000::/home/pi:/bin/bash\n",
        "home/pi/.bash_history": "ls\n",
        "root/.aws/config": "[default]\n",
        "var/www/html/config.php": "<?php\n",
    }
    for name, text in seed.items():
        path = root / "fs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
    for path in (root / "fs").rglob("*"):
        os.utime(path, (1776828137, 1776828137))
    out = root / "image.blood"
    subprocess.run([sys.executable, TOOL, "--full", "--honeyfs", root / "fs", "--output", out], check=True)
    image = out.read_text(encoding="utf-8")
    for row in (
        "pi|drwxr-xr-x|1000|1000|4096|Apr 22  2026",
        ".bash_history|-rw-------|1000|1000|3|Apr 22  2026",
        ".aws|drwx------|0|0|4096|Apr 22  2026",
        "config|-rw-------|0|0|10|Apr 22  2026",
        "config.php|-rw-r--r--|0|0|6|Apr 22  2026",
    ):
        assert row.replace("|", r"\t") in image, row
    assert "/home/guest" not in image and r"guest	" not in image

print("Added files keep their details")
