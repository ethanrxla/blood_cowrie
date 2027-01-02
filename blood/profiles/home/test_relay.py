"""Check the relay banner without authentication, and inference with a local mock."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "tests"), str(root / "tools")]
from probe import fixture
from check_worker import exchange

out = Path(sys.argv[1]).resolve()
suffix = ".exe" if os.name == "nt" else ""
worker = out / ("sensor" + suffix)
bridge = out / ("cowrie-bridge" + suffix)
sample = (out / "site.toml").read_text()
with tempfile.TemporaryDirectory() as tmp:
    directory = Path(tmp)
    config = directory / "test.toml"
    (directory / "userdb.txt").write_text("root:x:!disabled\n")
    config.write_text(sample.replace("enabled = false", "enabled = true", 1)
                      .replace("port = 2322", "port = 0")
                      .replace("etc/userdb.txt", "userdb.txt")
                      .replace('backend = "ollama"', 'backend = "disabled"')
                      .replace('json_file = ""', 'json_file = "events"'))
    with subprocess.Popen([bridge, worker, config], cwd=tmp, stdout=subprocess.PIPE, text=True) as proc:
        try:
            port = int(proc.stdout.readline())
            assert port > 1024 and port not in (2222, 22022, 11434)
            with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
                sock.sendall(b"PROXY TCP4 10.0.0.37 10.0.0.89 48519 2322\r\n")
                assert sock.makefile("rb").readline().startswith(b"SSH-2.0-OpenSSH_10.0p2 Debian-")
            log = directory / "events"
            for _ in range(100):
                if log.exists() and "cowrie.session.closed" in log.read_text():
                    break
                time.sleep(.05)
            events = [json.loads(line) for line in log.read_text().splitlines()]
            assert any(e.get("src_ip") == "10.0.0.37" and e.get("dst_ip") == "10.0.0.89"
                       for e in events), events
            print("PROXY destination, source and banner passed")
        finally:
            proc.terminate()

    env = dict(os.environ, COWRIE_BRIDGE_ID="52", COWRIE_SHELL_USER="root",
               COWRIE_PEER="10.0.0.37", COWRIE_PEER_PORT="48519",
               COWRIE_LOCAL_IP="10.0.0.89", COWRIE_LOCAL_PORT="2322")
    with fixture() as model:
        assert model.server_port not in (22, 2222, 22022, 11434)
        config.write_text(sample.replace("11434", str(model.server_port))
                          .replace("qwen2.5-coder:3b", "fixture"))
        with subprocess.Popen([worker, "--config", config, "--frames"], cwd=tmp, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8") as proc:
            try:
                assert "root@pantry" in proc.stdout.readline()
                assert exchange(proc, "hostname -I")[0].strip() == "10.0.0.89"
                assert "10.0.0.89/24" in exchange(proc, "ip -4 addr")[0]
                assert not model.seen
                text, end = exchange(proc, "chage -l root")
                assert text.strip() == "αb" and end["source"] == "ollama", (text, end)
                request, = model.seen
                assert request["raw"]
                prompt = request["prompt"]
                for token in ("pantry", "Debian GNU/Linux 13", "x86_64", "J3455", "10.0.0.89", "chage -l root"):
                    assert token in prompt, prompt
                assert not any(t in prompt.lower() for t in ("arm", "raspberry", "virtio", "cloud"))
                print("Session address and streamed mock Ollama prompt passed")
            finally:
                proc.stdin.close()
