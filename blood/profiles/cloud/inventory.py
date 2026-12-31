"""Installed profile tools and the virtual PCI bus."""
TOOLS = {
    "systemd": "systemctl journalctl systemd-analyze loginctl timedatectl hostnamectl systemd-detect-virt",
    "iproute2": "ss ip", "net-tools": "netstat ifconfig", "python3": "python3",
    "python-is-python3": "python", "dpkg": "dpkg dpkg-query", "apt": "apt apt-cache apt-mark",
    "procps": "sysctl free uptime", "kmod": "lsmod modinfo", "udev": "udevadm",
    "util-linux": "lsblk lscpu blkid findmnt zramctl lsns lslogins lsipc prlimit dmesg",
    "mount": "swapon mount", "coreutils": "stat numfmt tty df arch nproc uname", "libc-bin": "getent getconf locale",
    "rsync": "rsync", "pciutils": "lspci", "dmidecode": "dmidecode",
    "cloud-init": "cloud-init cloud-id", "cron": "crontab", "lsb-release": "lsb_release",
    "nginx": "nginx", "postgresql-client-17": "psql", "gunicorn": "gunicorn",
    "gcc": "gcc", "openssl": "openssl",
    "bash": "bash", "perl": "perl", "vim": "vi vim", "nano": "nano", "hostname": "hostname",
    "sudo": "sudo", "git": "git", "openssh-client": "ssh", "wget": "wget", "curl": "curl",
}
SBIN = "ifconfig sysctl modinfo blkid swapon zramctl dmidecode nginx".split()
PATHS = {name: "/usr/" + ("sbin/" if name in SBIN else "bin/") + name
         for tools in TOOLS.values() for name in tools.split()}
VERSIONS = {
    "net-tools": "2.10-1.3", "kmod": "34.2-2", "udev": "257.7-1",
    "mount": "2.41-5", "libc-bin": "2.41-12", "pciutils": "1:3.13.0-2",
    "dmidecode": "3.6-2", "lsb-release": "12.1-1", "postgresql-client-17": "17.5-1",
    "locales": "2.41-12", "hostname": "3.25",
}

# Slot, class, vendor, device, description, driver
PCI = [
    ("00:00.0", "0600", "8086", "1237", "Host bridge: Intel Corporation 440FX", ""),
    ("00:01.0", "0601", "8086", "7000", "ISA bridge: Intel Corporation PIIX3", ""),
    ("00:02.0", "0300", "1234", "1111", "VGA compatible controller: Device 1234:1111", "bochs-drm"),
    ("00:03.0", "0200", "1af4", "1000", "Ethernet controller: Red Hat, Inc. Virtio network device", "virtio-pci"),
    ("00:04.0", "0100", "1af4", "1001", "SCSI storage controller: Red Hat, Inc. Virtio block device", "virtio-pci"),
]


def hardware(data):
    devices = []
    for slot, kind, vendor, device, _, driver in PCI:
        addr = "0000:" + slot
        for root in ("sys/bus/pci/devices", "sys/devices/pci0000:00"):
            base = f"{root}/{addr}/"
            data[base+"vendor"] = "0x"+vendor
            data[base+"device"] = "0x"+device
            data[base+"class"] = "0x"+kind+"00"
            data[base+"uevent"] = f"PCI_ID={vendor}:{device}\nPCI_SLOT_NAME={addr}"
        devices.append(f"{int(slot[3:5], 16)*8:04x}\t{vendor}{device}\t0\t" + "0\t"*14 + driver)
    data["proc/bus/pci/devices"] = "\n".join(devices)
    data["proc/modules"] = "virtio_net 110592 0 - Live 0x0000000000000000\nvirtio_blk 32768 1 - Live 0x0000000000000000"
    data["etc/modules"] = "# /etc/modules: kernel modules to load at boot time."
    data["proc/net/dev"] = """Inter-|   Receive                                                |  Transmit
 face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed
    lo: 81376 416 0 0 0 0 0 0 81376 416 0 0 0 0 0 0
  eth0: 16360082 23091 0 0 0 0 0 0 9115022 19390 0 0 0 0 0 0"""
    data["proc/sys/net/ipv4/ip_forward"] = "0"
    data["proc/sys/vm/swappiness"] = "60"


def prune(dirs, metadata, links, contents):
    import re
    roots = ("/sys/bus/pci/devices", "/sys/devices/pci0000:00", "/proc/bus/pci", "/proc/net")
    # Retain only profile files and their parents under replaced seed trees.
    keep = set(contents)
    for path in contents:
        while "/" in path:
            path = path.rpartition("/")[0]
            keep.add(path)
    for path in list(links):
        if path.startswith(roots) or path == "/proc/bus" or links[path].startswith(roots[:2]):
            del links[path]
    for group in (dirs, metadata):
        for path in list(group):
            if path.startswith(roots):
                if path not in keep:
                    del group[path]
                else:
                    group[path][:] = [r for r in group[path] if path+"/"+r.split("\t")[0] in keep]
            elif path in ("/usr/bin", "/usr/sbin", "/etc/ssh"):
                group[path][:] = [r for r in group[path] if not re.match(r"(php[\d.]*|ssh_host_.*_key(\.pub)?)(\t|$)", r)]
