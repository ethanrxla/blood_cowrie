# SPDX-License-Identifier: BSD-3-Clause
"""Stage the full image outside the checkout and build one Blood entry point."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--entry", default="cowrie.worker.main")
    parser.add_argument("--honeyfs", type=Path)
    args = parser.parse_args()
    dest = args.output.resolve()
    dest.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="cowrie-", dir=os.environ.get("TEMP")) as tmp:
        stage = Path(tmp)
        for name in ("package.blood", "package.lock"):
            if (ROOT / name).is_file():
                shutil.copyfile(ROOT / name, stage / name)
        shutil.copytree(ROOT / "src", stage / "src")
        command = [sys.executable, str(ROOT / "tools/image.py"), "--full",
                   "--output", str(stage / "src/commands/image.blood")]
        if args.honeyfs:
            command.extend(["--honeyfs", str(args.honeyfs.resolve())])
        subprocess.run(command, check=True)
        # Blood binds each store to one absolute workspace root.
        subprocess.run(["blood", "--db", str(stage / "db"), "build", args.entry,
                        "-o", str(dest)], cwd=stage, check=True)


if __name__ == "__main__":
    main()
