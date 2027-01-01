"""Give the guest the public IPv4 address visitors connect to: address.py <staged profile> <staged blood dir> <address>"""
import ipaddress, pathlib, re, sys

profile, root, ip = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), ipaddress.IPv4Address(sys.argv[3])
net = ipaddress.ip_network(f"{ip}/24", strict=False)
raw = lambda a: a.packed[::-1].hex().upper()
gateway = net.network_address + 1
assert ip not in (net.network_address, gateway, net.broadcast_address), "not a usable guest address"
swap = {"192.0.2.20": str(ip), "192.0.2.1": str(gateway), "192.0.2.0": str(net.network_address),
        "192.0.2.255": str(net.broadcast_address), "140200C0": raw(ip), "010200C0": raw(gateway),
        "000200C0": raw(net.network_address)}
pattern = re.compile(r"(?<![\d.])(?:" + "|".join(re.escape(k) for k in sorted(swap, key=len, reverse=True)) + r")(?![\dA-F])")
for path in (profile / "cloud.py", profile / "cache.blood.in", root / "src/shell.blood", root / "src/commands/displays.blood"):
    old = path.read_text(encoding="utf-8")
    new = pattern.sub(lambda m: swap[m[0]], old)
    assert new != old, f"no address found in {path.name}"
    path.write_text(new, encoding="utf-8", newline=chr(10))
