# SPDX-License-Identifier: BSD-3-Clause
"""Loopback-only differential timing fixture. No real model, DNS, SSH or account."""
import argparse
import http.client
import json
import statistics
import subprocess
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

NOW = time.perf_counter_ns
GAP = 0.160


class Fixture(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_message(self, *args):
        pass

    def do_POST(self):
        assert self.path == "/api/generate"
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert request["model"] == "fixture"
        self.server.seen.append(request)
        if "Command: fail-request " in request["prompt"]:
            self.send_error(503)
            return
        a = '{"response":"α","done":false}\n'.encode()
        b = b'{"response":"b\\n","done":true}\n'
        if request["stream"]:
            self.server.peers.add(self.client_address)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            split = a.index(b"\xce") + 1
            for data in (a[:split], a[split:], b):
                if data == a[split:]:
                    self.server.first_send = NOW()
                self.wfile.write(b"%x\r\n" % len(data) + data + b"\r\n")
                self.wfile.flush()
                if data == a[split:]:
                    time.sleep(GAP)
                    self.server.final_send = NOW()
            self.wfile.write(b"0\r\n\r\n")
        else:
            time.sleep(GAP)
            data = '{"response":"αb\\n","done":true}'.encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)


@contextmanager
def fixture():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
    server.seen = []
    server.peers = set()
    server.first_send = 0
    server.final_send = 0
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def exchange(p, cmd):
    start = NOW()
    p.stdin.write(cmd + b"\n")
    p.stdin.flush()
    text = []
    first = 0
    while True:
        line = p.stdout.readline()
        assert line, "worker did not return the expected record"
        at = NOW()
        record = json.loads(line)
        if record["kind"] == "end":
            return "".join(text), record, first, start, at
        assert record["kind"] == "data"
        if not first:
            first = at
        text.append(record["text"])


def check(exe, n):
    with fixture() as server, subprocess.Popen(
        [str(exe.resolve()), "--frames", "--ollama", "fixture", "--port", str(server.server_port)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
    ) as p:
        timer = threading.Timer(25, p.kill)
        timer.start()
        try:
            assert exchange(p, b"pwd")[0] == "/home/guest\n"
            assert exchange(p, b"echo hello > note; cat note | wc -c")[0] == "6\n"
            assert exchange(p, b"echo 'a;b' | grep a")[0] == "a;b\n"
            assert exchange(p, b"x" * 32769)[1]["status"] == 2
            assert exchange(p, b"\xff")[1]["status"] == 2
            local = []
            for _ in range(n):
                text, end, _, start, at = exchange(p, b"whoami")
                assert text == "guest\n" and end["source"] == "local"
                local.append((at - start) / 1e6)
            assert not server.seen
            print(f"warm whoami x{n}: p50={statistics.median(local):.3f} ms "
                  f"p95={sorted(local)[int(.95*(n-1))]:.3f} ms, model calls=0", flush=True)
            streamed, finished, buffered, forwarded = [], [], [], []
            for _ in range(5):
                text, end, first, start, at = exchange(p, b"fixture-command")
                assert text == "αb\n" and end["status"] == 0, (text, end)
                assert first < server.final_send, "worker buffered the complete response"
                forwarded.append((first - server.first_send)/1e6)
                streamed.append((first - start)/1e6)
                finished.append((at - start)/1e6)
                # Match the hackathon's stream:false contract with the same fixture delay.
                h = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=4)
                t = NOW()
                try:
                    h.request("POST", "/api/generate", json.dumps(dict(server.seen[-1], stream=False)))
                    assert json.loads(h.getresponse().read())["response"] == text
                    buffered.append((NOW() - t)/1e6)
                finally:
                    h.close()
            print("model fixture x5, median ms: buffered={:.2f} first={:.2f} complete={:.2f}".format(
                *map(statistics.median, [buffered, streamed, finished])), flush=True)
            print(f"first record send to data frame, median={statistics.median(forwarded):.3f} ms", flush=True)
            assert len(server.peers) == 1, "streaming requests did not reuse the connection"
            assert "Command: fixture-command (exit 0)" in server.seen[-1]["prompt"]
            error, end, *_ = exchange(p, b"fail-request now")
            assert end["status"] == 1 and "local model unavailable" in error
            assert exchange(p, b"cat note")[0] == "hello\n"
            assert exchange(p, b"exit")[1]["stop"]
            assert p.wait(timeout=2) == 0
        finally:
            timer.cancel()
            if p.poll() is None:
                p.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("--runs", type=int, default=1000)
    args = parser.parse_args()
    check(args.exe, args.runs)
