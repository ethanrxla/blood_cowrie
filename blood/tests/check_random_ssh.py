# SPDX-License-Identifier: BSD-3-Clause
"""Exercise only a disposable loopback bridge with synthetic fixture identities."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

bridge, worker = sys.argv[1:]


@contextmanager
def listener(config):
    with subprocess.Popen([bridge, worker, config], stdout=subprocess.PIPE, text=True) as proc:
        try:
            port = int(proc.stdout.readline())
            assert port > 768 and port not in (2222, 22022, 11434)
            yield port
        finally:
            proc.terminate()


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    config, log, state = root / "fixture.toml", root / "events", root / "state"
    config.write_text(Path("cowrie.toml").read_text()
                      .replace('auth_class = "UserDB"', 'auth_class = "AuthRandom"')
                      .replace('"2,5,10"', '"3,3,0"')
                      .replace('auth_state = ""', f'auth_state = "{state}"')
                      .replace('json_file = ""', f'json_file = "{log}"')
                      .replace('enabled = false\naddress = "0.0.0.0"\nport = 2322',
                               'enabled = true\naddress = "127.0.0.1"\nport = 0'))
    ask = root / "ask"
    ask.write_text('#!/bin/sh\nhead -1 "$ANSWERS"\nsed -i 1d "$ANSWERS"\n')
    ask.chmod(0o700)
    expected = []

    def check(peer, answers, success, user="fixture"):
        addr = f"127.0.0.{peer}"
        prompts = root / str(peer)
        prompts.write_text("".join(f"fixture-{a}\n" for a in answers))
        env = dict(os.environ, SSH_ASKPASS=str(ask), SSH_ASKPASS_REQUIRE="force", DISPLAY=":0", ANSWERS=str(prompts))
        result = subprocess.run(["ssh", "-F", "/dev/null", "-b", addr, "-p", str(port),
                                 "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                                 "-o", "PreferredAuthentications=password", "-o", f"NumberOfPasswordPrompts={len(answers)}",
                                 f"{user}@127.0.0.1", "true"], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=20, env=env)
        assert result.returncode == (0 if success else 255), (peer, result.stderr)
        for i, a in enumerate(answers):
            kind = "success" if success and i == len(answers)-1 else "failed"
            expected.append((addr, user[:256], f"fixture-{a}"[:768], "cowrie.login." + kind))

    with listener(config) as port:
        check(2, "abc", True)
        check(2, "c", True)
        check(3, "c", False)
        check(3, "cd", False)
        check(3, "e", True)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda peer: check(peer, "abc", True), [4, 5]))
    with listener(config) as port:
        check(2, "c", True)
        check(3, "e", True)
    with listener(config) as port:
        for n in (128, 129, 256, 257):
            check(6, ["a"], False, "u" * n)
        for n in (512, 513, 768, 769):
            check(7, ["p" * (n - len("fixture-"))], False)
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    submitted = [r for r in rows if r["eventid"].startswith("cowrie.login.")]
    errors = []
    for raw in (b'{"peers":[', state.read_bytes().ljust(8388609, b" ")):
        state.write_bytes(raw)
        with listener(config) as port:
            try:
                check(8, "ab", False)
                check(8, "c", True)
                check(8, "c", True)
                assert any(f.read_bytes() == raw for f in root.glob("state.damaged*"))
                assert len(json.loads(state.read_bytes())["peers"]) == 1
            except AssertionError:
                errors.append(len(raw))
    print("unrecovered sizes", errors, "events before corruption", len(submitted), "expected 24")
    assert not errors
    for r, n in zip(submitted[-8:], (128, 129, 256, 257, 512, 513, 768, 769), strict=True):
        key = "username" if n < 512 else "password"
        assert r[key + "_bytes"] == n, (key, n, r[key + "_bytes"])
        assert r[key + "_truncated"] == (n > len(r[key]))
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    actual = [(r["src_ip"], r["username"], r["password"], r["eventid"]) for r in rows
              if r["eventid"] in ("cowrie.login.success", "cowrie.login.failed")]
    assert Counter(actual) == Counter(expected), (Counter(expected) - Counter(actual), Counter(actual) - Counter(expected))
    print(len(actual), "synthetic login events verified")
