"""Exercise the complete cloud program inventory through parsed shell commands."""
import re
from inventory import PATHS, TOOLS

# Common invocation and a required fragment of its result.
CASES = {
    "vi": ("--version", "VIM"), "vim": ("--version", "VIM"), "nano": ("--version", "nano"),
    "bash": ("--version", "5.2"), "perl": ("-v", "v5.40"), "hostname": ("-I", "192.0.2.20"),
    "nproc": ("--all", "1"), "uname": ("-m", "x86_64"),
    "systemctl": ("status cron --no-pager", "active (running)"),
    "journalctl": ("-n 1", "web-01"), "systemd-analyze": ("time", "Startup"),
    "loginctl": ("list-sessions", "root"), "timedatectl": ("status", "UTC"),
    "hostnamectl": ("--static", "web-01"), "systemd-detect-virt": ("--vm", "kvm"),
    "ss": ("-tln", ":5432"), "netstat": ("-lnt", ":8000"), "ip": ("addr show", "eth0"),
    "ifconfig": ("-a", "eth0"), "python3": ("-c 'print(1)'", "1"), "python": ("-V", "3.13"),
    "dpkg": ("-l bash", "ii  bash"), "dpkg-query": ("-W bash", "bash\t5."),
    "apt": ("list --installed", "bash/"), "apt-mark": ("showmanual", "bash"),
    "apt-cache": ("policy bash", "Installed: 5."), "sysctl": ("-a", "web-01"),
    "free": ("-m", "980"), "uptime": ("-s", "-"), "lsmod": ("--version", "kmod"),
    "modinfo": ("virtio_blk", "virtio_blk.ko"), "udevadm": ("--version", "257"),
    "lsblk": ("-f", "vda1"), "lscpu": ("--version", "util-linux"),
    "blkid": ("/dev/vda1", "ext4"), "findmnt": ("/", "vda1"),
    "zramctl": ("--version", "util-linux"), "lsns": ("--version", "util-linux"),
    "lslogins": ("--version", "util-linux"), "lsipc": ("--version", "util-linux"),
    "prlimit": ("--version", "util-linux"), "dmesg": ("-T", "KVM"),
    "swapon": ("--show", ""), "mount": ("-t ext4", "/dev/vda1"),
    "stat": ("/etc/hostname", "Size: 7"), "numfmt": ("--to=iec 1024", "1.0K"),
    "tty": ("-s", ""), "df": ("-h /", "vda1"), "arch": ("--version", "9.7"),
    "getent": ("passwd root", "root:x:0:0"), "getconf": ("LONG_BIT", "64"),
    "rsync": ("--version", "3.4.1"), "lspci": ("-nn", "1234:1111"),
    "dmidecode": ("-s system-product-name", "Droplet"), "cloud-init": ("status", "done"),
    "cloud-id": ("--help", "sage"), "crontab": ("-l", "archive-orders"),
    "lsb_release": ("-a", "trixie"), "nginx": ("-v", "1.26"), "psql": ("--version", "17."),
    "gunicorn": ("--version", "23."), "gcc": ("--version", "14."), "openssl": ("version", "3.5"),
    "locale": ("--help", "sage"), "sudo": ("-V", "sudo"), "git": ("--version", "2.47"),
    "ssh": ("-V", "OpenSSH_10"), "wget": ("--version", "1.25"), "curl": ("--version", "8.14"),
}


def programs(exchange, run):
    assert CASES.keys() == PATHS.keys(), CASES.keys() ^ PATHS.keys()
    errors = []
    for package, tools in TOOLS.items():
        run("dpkg -s "+package, "Package: "+package, "install ok installed")
        for name in tools.split():
            path = PATHS[name]
            assert run("dpkg-query -S "+path) == package+": "+path
            for query in ("which ", "command -v ", "type "):
                assert run(query+name) == (name+" is " if query == "type " else "")+path
            option, expected = CASES[name]
            for args in ("", " "+option, " --bad-option"):
                cmd = name+args
                text, end = exchange(cmd)
                status = end["status"]
                if (status == 127 or re.search("command not found|PHP 5|NVIDIA|upstart|raspberry|svr04", text, re.I)
                    or args == " "+option and (status or expected.lower() not in text.lower())
                    or args == " --bad-option" and (not status or "bad-option" not in text)):
                    errors.append((cmd, status, text[:120]))
    assert not errors, errors
    for cmd in ("which php", "command -v php", "type php", "dpkg -l php", "php", "php -v", "php --version"):
        text, end = exchange(cmd)
        assert end["status"] != 0 and "PHP 5" not in text, (cmd, text)
    run("dpkg -l bash | tail -1", "ii  bash")
    assert len(run("journalctl -n 1").splitlines()) == 1
    run("journalctl --no-pager -u nginx -n 1", "nginx.service")
    run("sysctl -n kernel.hostname", "web-01")
    run("python3 -c 'print(47)'", "47")
    print(f"{len(CASES)} cloud programs passed discovery, package and invocation checks")


def devices(exchange, run):
    run('echo "$SSH_CONNECTION|$SSH_CLIENT|$SSH_TTY"',
        "198.51.100.27 49380 192.0.2.20 22|198.51.100.27 49380 22|/dev/pts/0")
    assert run("tty") == "/dev/pts/0"
    for tool in ("ss", "netstat"):
        run(tool+" -nt", "198.51.100.27:49380", "192.0.2.20:22")
        for flags in ("-lnt", "-tln", "-t -l -n", "--tcp --listening --numeric"):
            text = run(tool+" "+flags, "[::]:22", "0.0.0.0:22", "0.0.0.0:80", "127.0.0.1:5432", "127.0.0.1:8000")
            assert "unix" not in text.lower() and "ssh" not in text and "49380" not in text
        assert "[::]" not in run(tool+" -4lnt")
    run("ip route", "192.0.2.1", "192.0.2.20")
    run("cat /proc/net/route", "010200C0", "eth0")
    run("cat /proc/net/arp", "192.0.2.1", "eth0")
    run("cat /proc/net/dev", "eth0:", "lo:")
    run("cat /proc/net/tcp", "140200C0:0016", f"1B6433C6:{49380:04X}", ":0050", ":1F40", ":1538")
    run("cat /proc/net/tcp6", ":0016")
    run("uname -s -v -n -r -m", "Linux web-01", "amd64", "x86_64")
    assert run("nproc") == "1"
    text, end = exchange("lspci | egrep VGA && lspci | grep 3D")
    assert text.count("VGA") == 1 and end["status"] == 1, (text, end)
    assert run("uname -m") == "x86_64"
    pci = run("lspci", "Virtio network", "Virtio block")
    assert pci.count("VGA") == 1 and "NVIDIA" not in pci
    slots = {"0000:"+row.split()[0] for row in pci.splitlines()}
    proc = {int(r.split()[0], 16): r.split()[1] for r in run("cat /proc/bus/pci/devices").splitlines()}
    assert len(slots) == len(proc)
    for root in ("/sys/bus/pci/devices", "/sys/devices/pci0000:00"):
        assert set(run("ls "+root).split()) == slots
        for slot in slots:
            base = root+"/"+slot+"/"
            ids = "".join(run("cat "+base+field).removeprefix("0x") for field in ("vendor", "device"))
            assert proc[int(slot[8:10], 16)*8] == ids
    run("cat /etc/modules", "modules")
    up, idle = map(float, run("cat /proc/uptime").split())
    assert 0 < idle < up
    assert abs(int(run("cat /proc/stat").split()[4])/100-idle) < 3
    print("Network, PCI and idle time checks passed")
