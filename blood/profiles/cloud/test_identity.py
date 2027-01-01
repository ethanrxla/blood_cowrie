"""Exercise the compiled worker using synthetic bridge frames, without sockets."""
import json
from test_programs import programs, devices
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import tomllib
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"tools"))
from check_worker import exchange

out = Path(sys.argv[1]).resolve()
config = tomllib.loads((out/"site.toml").read_text())
host = config["honeypot"]["hostname"]
home = host == "pantry"
assert host in ("pantry", "web-01")
ip = "10.0.0.67" if home else "192.0.2.20"
disk = "sda" if home else "vda"
app = "recipes" if home else "orders"
if home:
    assert config["ssh"]["proxy_protocol"]
    assert config["llm"]["backend"] == "ollama" and config["llm"]["model"] == "qwen2.5-coder:3b"
else:
    assert config["llm"]["backend"] == "disabled"
assert not any(config[k]["enabled"] for k in ("ssh", "telnet", "discord"))
assert config["ssh"]["ssh_version"] == "SSH-2.0-OpenSSH_10.0p2 Debian-7+deb13u4"
kernel = "6.12.48+deb13-amd64"
env = dict(os.environ, COWRIE_SHELL_MODE="shell", COWRIE_PTY="1", COWRIE_BRIDGE_ID="12345", COWRIE_SHELL_USER="root",
           COWRIE_PEER="198.51.100.27", COWRIE_LOCAL_IP=ip if home else "127.0.0.1",
           COWRIE_PEER_PORT="49380", COWRIE_LOCAL_PORT="2322")


def check(proc):
    prompt = json.loads(proc.stdout.readline())
    assert f"root@{host}" in prompt, prompt

    def run(cmd, *tokens):
        text, end = exchange(proc, cmd)
        assert end["status"] == 0 and all(t in text for t in tokens), (cmd, text, end)
        assert not re.search(r"raspberry|\bpi\b|aarch64|armv?\d*\b|svr04|mmcblk|i[36]86|ubuntu|bookworm", text, re.I), (cmd, text)
        forbidden = r"cloud-init|digitalocean|virtio|droplet|kvm|hypervisor|vda|web-01|DO-Regular|192\.0\.2\.|@LAN@|orders" if home else "/dev/sda"
        assert not re.search(forbidden, text, re.I), (cmd, text)
        return text.strip()

    for cmd in ("hostname", "uname -n", "cat /etc/hostname", "cat /proc/sys/kernel/hostname"):
        assert run(cmd) == host
    run("cat /etc/hosts", host)
    run("uname -a", f"Linux {host}", kernel, "x86_64")
    assert run("uname -r") == run("cat /proc/sys/kernel/osrelease") == kernel
    run("cat /proc/version", kernel, run("uname -v"))
    assert run("arch") == run("uname -m") == "x86_64"
    if home:
        assert run("nproc") == run("getconf _NPROCESSORS_ONLN") == "4"
        assert run("cat /proc/cpuinfo", "J3455").count("processor") == 4
        run("lscpu", "J3455", "0-3", "x86_64")
        run("hostnamectl", host, kernel, "Debian GNU/Linux 13", "NUC6CAYH", run("cat /etc/machine-id"))
        for path in ("/sys/class/dmi/id", "/sys/devices/virtual/dmi/id"):
            assert run("cat "+path+"/sys_vendor") == run("dmidecode -s system-manufacturer") == "Intel Corporation"
            assert run("cat "+path+"/product_name") == run("dmidecode -s system-product-name") == "NUC6CAYH"
        for cmd in ("systemd-detect-virt", "systemd-detect-virt --vm"):
            text, end = exchange(proc, cmd)
            assert text.strip() == "none" and end["status"] == 1, (cmd, text, end)
        for cmd in ("cloud-init status", "cloud-id", "lsusb", "lshw", "which cloud-init", "ls /etc/cloud", "cat /var/log/cloud-init.log"):
            assert exchange(proc, cmd)[1]["status"] != 0, cmd
    else:
        assert run("nproc") == run("getconf _NPROCESSORS_ONLN") == "1"
        assert run("cat /proc/cpuinfo", "DO-Regular", "hypervisor").count("processor") == 1
        assert re.search(r"CPU\(s\):\s+1\n", run("lscpu", "KVM", "x86_64", "DO-Regular"))
        assert run("systemd-detect-virt") == "kvm"
        run("hostnamectl", host, "kvm", kernel, "Debian GNU/Linux 13", "Droplet", run("cat /etc/machine-id"))
        for path in ("/sys/class/dmi/id", "/sys/devices/virtual/dmi/id"):
            assert run("cat "+path+"/sys_vendor") == "DigitalOcean"
            assert run("cat "+path+"/product_name") == "Droplet"
    run("cat /etc/os-release", "trixie", 'VERSION_ID="13"')
    run("cat /usr/lib/os-release", "trixie")
    assert run("cat /etc/debian_version").startswith("13.")
    if home:
        assert run("cat /proc/meminfo").split()[1] == run("free").splitlines()[1].split()[1] == "8060928"
        run("free -m", "7872")
        run("free -h", "7.7Gi")
    else:
        assert run("cat /proc/meminfo").split()[1] == run("free").splitlines()[1].split()[1] == "1003520"
        run("free -m", "980")
        run("free -h", "980Mi")
    boot = datetime.strptime(run("uptime -s"), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    up = float(run("cat /proc/uptime").split()[0])
    assert abs(time.time()-boot.timestamp()-up) < 5
    run("uptime", f"{int(up//86400)} days")
    run("cat /proc/stat", f"btime {int(boot.timestamp())}")
    if home:
        run("dmesg", kernel, "NUC6CAYH", "sda")
        run("ls /sys/devices/system/cpu", "cpu0", "cpu3")
        run("ls /sys/block", "sda")
        run("lsmod", "r8169", "i915", "ahci")
        run("df", "/dev/sda1", "230000000")
        run("df -h", "/dev/sda1", "220G")
        run("lsblk", "sda1", "224G")
        run("cat /etc/fstab /proc/mounts", "/dev/sda1")
        run("ifconfig eth0", ip)
        run("cat /proc/partitions /proc/cmdline", "sda1")
        run("cat /etc/network/interfaces.d/lan", "eth0 inet dhcp")
        run("cat /proc/modules", "ahci", "i915")
        run("cat /sys/devices/system/cpu/online", "0-3")
        run("cat /proc/stat", "cpu3")
        run("ls /dev", "sda", "sda1")
        run("netstat -rn", "10.0.0.1")
    else:
        run("dmesg", kernel, "KVM", "vda")
        assert "cpu1" not in run("ls /sys/devices/system/cpu", "cpu0")
        assert "vdb" not in run("ls /sys/block", "vda")
        run("cat /var/log/cloud-init.log", boot.strftime("%F"), "DataSourceDigitalOcean")
        run("cloud-init status", "done")
        run("df", "/dev/vda1", "30822400")
        run("df -h", "/dev/vda1", "30G")
        run("lsblk", "vda1", "30G")
        run("cat /etc/fstab /proc/mounts", "/dev/vda1")
    run("ssh -V", "OpenSSH_10.0p2 Debian-7+deb13u4")
    run("dpkg -s openssh-client", "1:10.0p1-7+deb13u4")
    address = next(line.split()[0] for line in run("cat /etc/hosts").splitlines() if host in line.split()[1:])
    assert run("hostname -i") == address == "127.0.1.1"
    assert run("getent hosts "+host).split() == [address, host]
    assert run("hostname -I") == ip
    for flags in ("", " -k", " -h"):
        table = run("df"+flags).splitlines()
        for path, mount in (("/", "/"), ("/etc/hosts", "/"), ("/dev/null", "/dev"), ("/dev/shm", "/dev/shm")):
            row = next(line for line in table if line.split()[-1] == mount)
            assert run("df"+flags+" "+path).splitlines() == [table[0], row]
        for path in ("/proc", "/proc/cpuinfo"):
            assert run("df"+flags+" "+path).splitlines()[1].split() == ["proc", "0", "0", "0", "-", "/proc"]
    assert exchange(proc, "df /nonexistent-aw")[1]["status"] == 1

    nodes = {"null": (1, 3), "zero": (1, 5), "full": (1, 7),
             "random": (1, 8), "urandom": (1, 9), "tty": (5, 0)}
    for part in ("", "1"):
        nodes[disk+part] = (8 if home else 252, int(part or 0))
    listing = run("ls -l /dev")
    found = {k: run("find /dev -type "+k).splitlines() for k in "bcf"}
    for name, (major, minor) in nodes.items():
        path = "/dev/"+name
        block = name.startswith(disk)
        kind, mode, group, bits = ("block", "brw-rw----", "disk", "660") if block else ("character", "crw-rw-rw-", "root", "666")
        if block:
            run("lsblk", f"{major}:{minor}")
        prefix = f"{mode} 1 root {group} {major}, {minor} "
        assert any(line.startswith(prefix) and line.endswith(" "+name) for line in listing.splitlines()), name
        run("ls -l "+path, prefix)
        run("stat "+path, kind+" special file", "Size: 0", "0"+bits+"/"+mode, f"Device type: {major},{minor}")
        assert run("stat -c '%F %a %U %G %t:%T %Hr:%Lr' "+path) == f"{kind} special file {bits} root {group} {major:x}:{minor:x} {major}:{minor}"
        run("file "+path, f"{kind} special ({major}/{minor})")
        for k in "bcf":
            expected = k == kind[0]
            assert (path in found[k]) == expected, (path, k, found)
            assert exchange(proc, f"test -{k} {path}")[1]["status"] == int(not expected), (path, k)
    assert not run("echo discarded > /dev/null; cat /dev/null")
    run("test -c /dev/null")
    ram = int(run("cat /proc/meminfo").split()[1])
    for cmd, header, rss, percent in (("ps aux", "USER", 5, 3), ("top -bn1", "PID", 5, 9)):
        lines = run(cmd).splitlines()
        start = next(i for i, line in enumerate(lines) if line.strip().startswith(header))
        rows = [line.split() for line in lines[start+1:] if line.strip()]
        assert len(rows) >= 17
        for row in rows:
            assert row[percent] == f"{100*int(row[rss])/ram:.1f}", row
    if home:
        import base64
        import gzip
        backup = "/var/backups/recipes.sql.gz"
        run("file "+backup, "gzip compressed data")
        raw = base64.b64decode(run("cat "+backup+" | base64"))
        assert len(raw) == int(run("stat -c %s "+backup))
        assert b"CREATE TABLE public.recipes" in gzip.decompress(raw)

    run("ip addr", "eth0", run("hostname -I")+"/24")
    run("cat /sys/class/net/eth0/address", "02:00:00:00:00:14")
    run("netstat -lnt", ":80 ", ":8000 ", ":5432 ")
    run(f"cat /sys/block/{disk}/size", "468862128" if home else "62914560")
    for cmd in ("ps aux", "ps -ef"):
        run(cmd, "nginx", "postgres", "gunicorn", "sshd")
    run("cat /proc/445/comm", "postgres")
    run(f"systemctl status {app}", "active (running)")
    for cmd in ("dpkg -l", "apt list --installed", "cat /var/lib/dpkg/status"):
        run(cmd, "amd64", "rsync" if home else "cloud-init", "postgresql-17", "nginx", "openssh-server", kernel)
    run("dpkg -l | grep nginx", "nginx")
    run("ssh -V", config["ssh"]["ssh_version"].removeprefix("SSH-2.0-"))
    run("cat /root/.bash_history /home/deploy/.bash_history", app, "git pull")
    run(f"cat /srv/{app}/settings.ini", app+"_app", ".invalid")
    if home:
        run("cat /root/.backup.ini", "vault.home.invalid")
        run("cat /var/backups/manifest.txt", "recipes.sql.gz")
    else:
        run("cat /root/.aws/credentials", "EXAMPLE-ARCHIVE-ONLY")
    run("crontab -l", "archive-"+app)
    run("cat /var/log/auth.log", host)
    run("cat /var/log/nginx/access.log", "GET /")
    print(host, "identity checks passed")
    devices(lambda cmd: exchange(proc, cmd), run, home, ip)
    programs(lambda cmd: exchange(proc, cmd), run, home, ip)
    if "--compare-debian" in sys.argv:
        from compare_debian import compare
        compare(lambda cmd: exchange(proc, cmd))


with tempfile.TemporaryDirectory() as tmp:
    # Always exercise deterministic replies offline, including unknown commands.
    cfg = Path(tmp)/"offline.toml"
    cfg.write_text((out/"site.toml").read_text().replace('backend = "ollama"', 'backend = "disabled"'))
    with subprocess.Popen([out/("sensor.exe" if os.name == "nt" else "sensor"), "--config", cfg, "--frames"],
                          cwd=tmp, env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True, encoding="utf-8") as proc:
        try:
            check(proc)
        finally:
            proc.stdin.close()
