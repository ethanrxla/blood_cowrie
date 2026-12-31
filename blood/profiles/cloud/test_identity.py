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
assert config["llm"]["backend"] == "disabled"
assert not any(config[k]["enabled"] for k in ("ssh", "telnet", "discord"))
assert config["ssh"]["ssh_version"] == "SSH-2.0-OpenSSH_10.0p1 Debian-7+deb13u4"
kernel = "6.12.48+deb13-amd64"
env = dict(os.environ, COWRIE_SHELL_MODE="shell", COWRIE_PTY="1", COWRIE_BRIDGE_ID="12345", COWRIE_SHELL_USER="root",
           COWRIE_PEER="198.51.100.27", COWRIE_LOCAL_IP="127.0.0.1",
           COWRIE_PEER_PORT="49380", COWRIE_LOCAL_PORT="2322")


def check(proc):
    prompt = json.loads(proc.stdout.readline())
    assert "root@web-01" in prompt, prompt

    def run(cmd, *tokens):
        text, end = exchange(proc, cmd)
        assert end["status"] == 0 and all(t in text for t in tokens), (cmd, text, end)
        assert not re.search(r"raspberry|\bpi\b|aarch64|armv?\d*\b|svr04|/dev/sda|mmcblk|i[36]86|ubuntu|bookworm", text, re.I), (cmd, text)
        return text.strip()

    for cmd in ("hostname", "uname -n", "cat /etc/hostname", "cat /proc/sys/kernel/hostname"):
        assert run(cmd) == "web-01"
    run("cat /etc/hosts", "web-01")
    run("uname -a", "Linux web-01", kernel, "x86_64")
    assert run("uname -r") == run("cat /proc/sys/kernel/osrelease") == kernel
    run("cat /proc/version", kernel, run("uname -v"))
    assert run("arch") == run("uname -m") == "x86_64"
    assert run("nproc") == run("getconf _NPROCESSORS_ONLN") == "1"
    assert run("cat /proc/cpuinfo", "DO-Regular", "hypervisor").count("processor") == 1
    assert re.search(r"CPU\(s\):\s+1\n", run("lscpu", "KVM", "x86_64", "DO-Regular"))
    assert run("systemd-detect-virt") == "kvm"
    run("hostnamectl", "web-01", "kvm", kernel, "Debian GNU/Linux 13", "Droplet", run("cat /etc/machine-id"))
    for path in ("/sys/class/dmi/id", "/sys/devices/virtual/dmi/id"):
        assert run("cat "+path+"/sys_vendor") == "DigitalOcean"
        assert run("cat "+path+"/product_name") == "Droplet"
    run("cat /etc/os-release", "trixie", 'VERSION_ID="13"')
    run("cat /usr/lib/os-release", "trixie")
    assert run("cat /etc/debian_version").startswith("13.")
    assert run("cat /proc/meminfo").split()[1] == run("free").splitlines()[1].split()[1] == "1003520"
    run("free -m", "980")
    run("free -h", "980Mi")
    boot = datetime.strptime(run("uptime -s"), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    up = float(run("cat /proc/uptime").split()[0])
    assert abs(time.time()-boot.timestamp()-up) < 5
    run("uptime", f"{int(up//86400)} days")
    run("cat /proc/stat", f"btime {int(boot.timestamp())}")
    run("dmesg", kernel, "KVM", "vda")
    assert "cpu1" not in run("ls /sys/devices/system/cpu", "cpu0")
    assert "vdb" not in run("ls /sys/block", "vda")
    run("cat /var/log/cloud-init.log", boot.strftime("%F"), "DataSourceDigitalOcean")
    run("cloud-init status", "done")
    run("df", "/dev/vda1", "30822400")
    run("df -h", "/dev/vda1", "30G")
    run("lsblk", "vda1", "30G")
    run("cat /etc/fstab /proc/mounts", "/dev/vda1")
    run("ip addr", "eth0", run("hostname -I")+"/24")
    run("cat /sys/class/net/eth0/address", "02:00:00:00:00:14")
    run("netstat -lnt", ":80 ", ":8000 ", ":5432 ")
    run("cat /sys/block/vda/size", "62914560")
    for cmd in ("ps aux", "ps -ef"):
        run(cmd, "nginx", "postgres", "gunicorn", "sshd")
    run("cat /proc/445/comm", "postgres")
    run("systemctl status orders", "active (running)")
    for cmd in ("dpkg -l", "apt list --installed", "cat /var/lib/dpkg/status"):
        run(cmd, "amd64", "cloud-init", "postgresql-17", "nginx", "openssh-server", kernel)
    run("dpkg -l | grep nginx", "nginx")
    run("ssh -V", config["ssh"]["ssh_version"].removeprefix("SSH-2.0-"))
    run("cat /root/.bash_history /home/deploy/.bash_history", "orders", "git pull")
    run("cat /srv/orders/settings.ini", "orders_app", ".invalid")
    run("cat /root/.aws/credentials", "EXAMPLE-ARCHIVE-ONLY")
    run("crontab -l", "archive-orders")
    run("cat /var/log/auth.log", "web-01")
    run("cat /var/log/nginx/access.log", "GET /")
    print("Cloud identity checks passed")
    devices(lambda cmd: exchange(proc, cmd), run)
    programs(lambda cmd: exchange(proc, cmd), run)
    if "--compare-debian" in sys.argv:
        from compare_debian import compare
        compare(lambda cmd: exchange(proc, cmd))


with tempfile.TemporaryDirectory() as tmp:
    with subprocess.Popen([out/"sensor", "--config", out/"site.toml", "--frames"],
                          cwd=tmp, env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as proc:
        try:
            check(proc)
        finally:
            proc.stdin.close()
