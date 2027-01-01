"""Check key exchange and the bridge-to-worker handoff without logging in."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"tools"))
from check_worker import exchange

out = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    directory = Path(tmp)
    names = ["rsa", "ecdsa", "ed25519"]
    for name in names:
        subprocess.run(["ssh-keygen", "-q", "-t", name, "-N", "", "-C", "discard-comment",
                        "-f", name], check=True, cwd=tmp)
    config = (out/"site.toml").read_text().replace("enabled = false", "enabled = true", 1)
    config = config.replace("port = 2322", "port = 0").replace("etc/userdb.txt", "userdb.txt")
    config = config.replace('host_key = ""', 'host_key = "' + ",".join(names) + '"')
    (directory/"site.toml").write_text(config)
    (directory/"userdb.txt").write_text("root:x:!disabled\n")
    wrapper = directory/"worker"
    wrapper.write_text("""#!/bin/sh
if [ "$3" = "--transport-events" ]; then
    printf '%s' "$COWRIE_PUBLIC_KEYS" > public.txt
fi
exec "$SENSOR" "$@"
""")
    wrapper.chmod(0o700)
    with subprocess.Popen([out/"cowrie-bridge", wrapper, "site.toml"], cwd=tmp,
                          env=dict(os.environ, SENSOR=str(out/"sensor")),
                          stdout=subprocess.PIPE, text=True) as bridge:
        try:
            port = int(bridge.stdout.readline())
            assert port > 1024 and port not in (2222, 22022, 11434)
            rows = subprocess.check_output(["ssh-keyscan", "-T", "5", "-p", str(port),
                                            "-t", ",".join(names), "127.0.0.1"], text=True)
        finally:
            bridge.terminate()
    wire = {" ".join(row.split()[1:3]) for row in rows.splitlines() if not row.startswith("#")}
    keys = (directory/"public.txt").read_text()
    assert len(wire) == 3 and set(keys.splitlines()) == wire
    env = dict(os.environ, COWRIE_BRIDGE_ID="42", COWRIE_SHELL_USER="root",
               COWRIE_PEER="198.51.100.27", COWRIE_LOCAL_IP="127.0.0.1",
               COWRIE_PEER_PORT="49380", COWRIE_LOCAL_PORT=str(port), COWRIE_PUBLIC_KEYS=keys)
    with subprocess.Popen([out/"sensor", "--config", out/"site.toml", "--frames"],
                          cwd=tmp, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as worker:
        try:
            assert "web-01" in json.loads(worker.stdout.readline())
            for name in names:
                text, end = exchange(worker, f"cat /etc/ssh/ssh_host_{name}_key.pub")
                assert end["status"] == 0 and text.strip() in wire, name
                wire.remove(text.strip())
            assert not wire
        finally:
            worker.stdin.close()
print("Three public keys matched loopback SSH key exchange")
