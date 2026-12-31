# SPDX-License-Identifier: BSD-3-Clause
"""Exercise only new --network none containers. No host SSH, model or published port."""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from check_xynprize import check

STOCK = "cowrie/cowrie@sha256:0e3237cd74b5f838b0e5ca7fbd12eb9667592b50ae66317f55d3a18227baea9e"
LIMITS = ["--cap-drop=ALL", "--security-opt=no-new-privileges", "--read-only",
          "--memory=256m", "--memory-swap=256m", "--cpus=0.5", "--pids-limit=256"]
STOCK_DIR = "/cowrie/cowrie-git"


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def memory(cid):
    return docker("stats", "--no-stream", "--format", "{{.MemUsage}}", cid)


def wait_listener(probe):
    # Observe LISTEN in the shared namespace without creating a session.
    subprocess.run([*probe, "ready"], check=True, timeout=75)


def start(stack, image, mounts):
    cid = docker("run", "-d", "--network=none", *LIMITS, *mounts, image)
    stack.callback(docker, "rm", "-fv", cid)
    info = json.loads(docker("inspect", cid))[0]
    limits = info["HostConfig"]
    assert limits["NetworkMode"] == "none" and limits["ReadonlyRootfs"]
    assert limits["Memory"] == limits["MemorySwap"] == 256 * 1024 * 1024
    assert limits["NanoCpus"] == 500000000 and limits["CapDrop"] == ["ALL"]
    assert info["Config"]["User"].split(":")[0] not in ("", "0", "root")
    if image != STOCK:
        assert {m["Destination"] for m in info["Mounts"] if m["RW"]} == {"/log", "/state"}
    return cid


def run(options, stock):
    with ExitStack() as stack:
        config = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        (config / "userdb.txt").write_text("root:x:fixture\n*:x:!*\n")
        (config / "hostname").write_text("node-lab\n")
        (config / "banner").write_text("SSH-2.0-OpenSSH_9.8 Lab\n")
        (config / "persona.json").write_text(json.dumps([
            {"path": "/opt/demo/info", "data": "sample-data\n"}]))
        (config / "cowrie.cfg").write_text(
            "[honeypot]\nhostname = node-lab\nttylog = false\n"
            "[ssh]\nenabled = true\nlisten_endpoints = tcp:2322:interface=127.0.0.1\n"
            "[telnet]\nenabled = false\n[output_jsonlog]\nenabled = true\n")
        # TemporaryDirectory is 0700 on Linux. Only the synthetic fixtures
        # are shared with the containers' unprivileged users.
        config.chmod(0o755)
        for fixture in config.iterdir():
            fixture.chmod(0o644)
        if stock:
            mounts = []
            for file in ("cowrie.cfg", "userdb.txt"):
                mounts.extend(["-v", f"{config / file}:{STOCK_DIR}/etc/{file}:ro"])
            cid = start(stack, STOCK, mounts)
            relay_args = []
        else:
            volume = docker("volume", "create")
            stack.callback(docker, "volume", "rm", volume)
            cid = start(stack, options.image, [
                "-v", f"{config}:/config:ro", "-v", "/log", "-v", "/state",
                "-v", f"{volume}:/xynprize/relay:ro"])
            relay_args = ["-v", f"{volume}:/lab/relay/decoy",
                          "-v", f"{options.agent / 'relay.py'}:/relay.py:ro"]
        probe = ["docker", "run", "--rm", "-i", "--network", f"container:{cid}",
                 "--cap-drop=ALL", "--security-opt=no-new-privileges", "--read-only",
                 *relay_args, options.client]
        try:
            wait_listener(probe)
            time.sleep(5)
            print("stock" if stock else "blood", "idle", memory(cid), flush=True)
            with subprocess.Popen([*probe, "bench"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True) as p:
                for count in (1, 20):
                    line = p.stdout.readline()
                    if not line:
                        raise RuntimeError(f"client stopped before {count}-session sample")
                    result = json.loads(line)
                    assert result["sessions"] == count
                    print(result, memory(cid), flush=True)
                    p.stdin.write("\n")
                    p.stdin.flush()
                p.communicate(timeout=30)
                assert p.returncode == 0
            if stock:
                return
            # Let logger children flush their final closed events.
            time.sleep(2)
            subprocess.run([*probe, "exercise"], check=True, timeout=120)
            time.sleep(2)
            key = subprocess.check_output([*probe, "key"], timeout=40)
            docker("restart", cid)
            wait_listener(probe)
            assert key == subprocess.check_output([*probe, "key"], timeout=40)
            time.sleep(1)
            log = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "cowrie.json"
            docker("cp", f"{cid}:/log/cowrie.json", str(log))
            events = check(options.agent / "normalize.py", log)
            transfers = [e["metadata"] for e in events if e["event_type"] == "file_transfer"]
            assert len(transfers) == 3, transfers
            assert transfers[0]["url"] == "http://127.0.0.1:18080/script.sh"
            assert json.loads(transfers[0]["args"]) == ["-O", "/tmp/script.sh", transfers[0]["url"]]
            assert transfers[1]["url"] == "https://127.0.0.1:18080/test"
            assert json.loads(transfers[1]["args"]) == ["-L", transfers[1]["url"]]
            assert transfers[2] == {"filename": "demo.txt", "size": 7,
                                    "shasum": hashlib.sha256(b"fixture").hexdigest()}
            assert any(e["event_type"] == "login_attempt" for e in events)
        except Exception:
            subprocess.run(["docker", "logs", "--tail", "20", cid])
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("client")
    parser.add_argument("agent", type=Path, help="Xynprize agent/xynprize_agent directory")
    parser.add_argument("--only", choices=["blood", "stock"])
    opts = parser.parse_args()
    opts.agent = opts.agent.resolve()
    if opts.only != "stock":
        run(opts, False)
    if opts.only != "blood":
        run(opts, True)
