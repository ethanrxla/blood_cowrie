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
    devices = ("lspci", "lsusb", "lshw", "dmidecode", "dmesg")
    seed["proc/cpuinfo"] = "model name : Fixture CPU\n"
    seed["sys/class/dmi/id/product_name"] = "Fixture system\n"
    seed.update({f"hardware/{name}": f"Fixture {name}\n" for name in devices})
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

    for name in devices:
        assert f'"{name}" => .Some("Fixture {name}\\n")' in image, name
    assert "Fixture CPU" in image and "Fixture system" in image
    assert '"/hardware' not in image and "GeForce" not in image

    # A partial profile must not fall back to the seed desktop's PCI inventory.
    (root / "fs/hardware/lspci").unlink()
    subprocess.run([sys.executable, TOOL, "--full", "--honeyfs", root / "fs", "--output", out], check=True)
    image = out.read_text(encoding="utf-8")
    assert '"lspci" => .Some(' not in image and "GeForce" not in image

print("Added files keep their details and hardware comes from the profile")
