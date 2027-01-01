"""Build the home worker and transport in an isolated tree on Windows or Linux."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

home = Path(__file__).resolve().parent
cloud = home.parent / "cloud"
root = home.parents[1]
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
suffix = ".exe" if os.name == "nt" else ""
env = dict(os.environ, PYTHONUTF8="1")
env.pop("BLOOD_DB", None)


def run(*args):
    subprocess.run(args, env=env, check=True)


with tempfile.TemporaryDirectory(prefix="home-build-") as tmp:
    stage = Path(tmp)
    engine = stage / "blood"
    for directory in ("tools", "src"):
        shutil.copytree(root / directory, engine / directory)
    for name in ("package.blood", "package.lock"):
        shutil.copy(root / name, engine)
    data = Path("src/cowrie/data")
    for name in ("fs.pickle", "cmdoutput.json", "txtcmds"):
        source = root.parent / data / name
        target = stage / data / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            shutil.copy(source, target)
    for source in (cloud / "cloud.py", cloud / "inventory.py", home / "mini.py"):
        shutil.copy(source, engine / "tools")
    run(sys.executable, cloud / "cloud.py", engine, home)
    args = ["--blood-source", env["BLOOD_SOURCE"]] if env.get("BLOOD_SOURCE") else []
    run(sys.executable, engine / "tools/build.py", "--entry", "cowrie.main", *args,
        "--honeyfs", stage / "honeyfs", "-o", out / ("sensor" + suffix))
    bridge = stage / "bridge"
    shutil.copytree(root / "transport-rs", bridge, ignore=shutil.ignore_patterns("target"))
    run(sys.executable, cloud / "bridge.py", bridge / "src/main.rs")
    env.setdefault("CARGO_TARGET_DIR", str(stage / "target"))
    run("cargo", "build", "--release", "--locked", "--manifest-path", bridge / "Cargo.toml")
    shutil.copy(Path(env["CARGO_TARGET_DIR"]) / "release" / ("cowrie-bridge" + suffix), out)
    shutil.copy(home / "site.toml", out)
