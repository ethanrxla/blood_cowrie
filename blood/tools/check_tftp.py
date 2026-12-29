# SPDX-License-Identifier: BSD-3-Clause
"""Build a test-only Blood client and exercise UDP on ephemeral loopback ports."""
import hashlib
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ENTRY = """
pub fn main() -> u8 {
    provide { std.sys.Host } {
        let args = std.os.args()
        let port = std.num.parse_u16(args[0]) ?? return 2
        let server = std.sys.SocketAddr.parse_ip("127.0.0.1", port) ?? return 2
        let data = receive_tftp(server, "sample", 515) ?? return 1
        if digest_name(data) != args[1] { return 3 }
        return 0
    }
}
"""


def listener():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    sock.settimeout(8)
    return sock


def check(exe, mode):
    block = bytes(range(256)) * 2
    digest = hashlib.sha256(block + b"end").hexdigest()
    with listener() as server, listener() as transfer:
        with subprocess.Popen([exe, str(server.getsockname()[1]), digest]) as client:
            try:
                request, peer = server.recvfrom(1024)
                assert request == b"\0\1sample\0octet\0"
                for _ in range(2):
                    transfer.sendto(b"\0\3\0\1" + block, peer)
                    assert transfer.recvfrom(1024) == (b"\0\4\0\1", peer)
                sender = server if mode == "wrong-peer" else transfer
                sender.sendto(b"\0\3\0\2" + (b"long" if mode == "oversize" else b"end"), peer)
                if mode == "success":
                    assert transfer.recvfrom(1024) == (b"\0\4\0\2", peer)
                assert client.wait(timeout=5) == (0 if mode == "success" else 1)
            finally:
                if client.poll() is None:
                    client.kill()
    print("TFTP", mode, "passed")


def main():
    with tempfile.TemporaryDirectory(dir=os.environ.get("TEMP")) as tmp:
        stage = Path(tmp)
        for name in ("package.blood", "package.lock"):
            if (ROOT / name).exists():
                shutil.copyfile(ROOT / name, stage / name)
        shutil.copytree(ROOT / "src", stage / "src")
        root = stage / "src/main.blood"
        root.write_text(root.read_text().split("pub fn main()", 1)[0] + ENTRY)
        exe = stage / "client.exe"
        subprocess.run(["blood", "--db", str(stage / "db"), "build", "cowrie.main",
                        "-o", str(exe)], cwd=stage, check=True)
        for mode in ("success", "oversize", "wrong-peer"):
            check(exe, mode)


if __name__ == "__main__":
    main()
