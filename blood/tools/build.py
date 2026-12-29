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
    parser.add_argument("--blood-source", type=Path, help="matching local Blood checkout for offline archive dependencies")
    args = parser.parse_args()
    dest = args.output.resolve()
    dest.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="cowrie-", dir=os.environ.get("TEMP")) as tmp:
        stage = Path(tmp)
        for name in ("package.blood", "package.lock"):
            if (ROOT / name).is_file():
                shutil.copyfile(ROOT / name, stage / name)
        shutil.copytree(ROOT / "src", stage / "src")
        # Only the full image uses Blood's bounded archive readers.
        manifest = stage / "package.blood"
        deps = 'Dep { name: "tar", source: .Blood, caps: [] }, Dep { name: "zip", source: .Blood, caps: [] }, '
        if args.blood_source:
            for name in ("tar", "zip"):
                shutil.copytree(args.blood_source / "pkg" / name, stage / name)
                deps = deps.replace('source: .Blood', 'source: .Path { path: "./' + name + '" }', 1)
        manifest.write_text(manifest.read_text().replace("deps: [", "deps: [" + deps, 1))
        if args.blood_source:
            package, grants = manifest.read_text().split("grants:", 1)
            manifest.write_text(package + "}\n")
            (stage / "workspace.blood").write_text('Workspace { members: [".", "tar", "zip"]\n grants:' + grants)
        shutil.copyfile(ROOT / "tools/full_readers.blood.in", stage / "src/commands/archive_reader.blood")
        subprocess.run(["blood", "pkg", "lock", *(["--offline"] if args.blood_source else [])], cwd=stage, check=True)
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
