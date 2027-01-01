"""Compile a synthetic, offline Debian guest in a disposable engine tree."""
import inventory
import os
import sys
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent
IP = "192.0.2.20"
MODEL = "DO-Regular"
MACHINE = "64c9a035b5984effae48f16c756bcfa7"
CRON = "15 2 * * * /usr/local/bin/archive-orders >> /var/log/archive.log 2>&1"
PACKAGES = {
    "file": "1:5.46-5", "apt": "3.0.3", "base-files": "13.8", "bash": "5.2.37-2",
    "cloud-init": "25.1.4-1", "coreutils": "9.7-3", "cron": "3.0pl1-197",
    "curl": "8.14.1-2", "dpkg": "1.22.21", "git": "2.47.3-0+deb13u1",
    "iproute2": "6.15.0-1", "linux-image-6.12.48+deb13-amd64": "6.12.48-1",
    "nginx": "1.26.3-3+deb13u12", "openssh-client": "1:10.0p1-7+deb13u4",
    "openssh-server": "1:10.0p1-7+deb13u4", "openssl": "3.5.1-1",
    "postgresql-17": "17.5-1", "procps": "2:4.0.4-9", "python3": "3.13.5-1",
    "python3-gunicorn": "23.0.0-1", "systemd": "257.7-1", "util-linux": "2.41-5",
    "wget": "1.25.0-2", "python-is-python3": "3.13.1-1", "gcc": "4:14.2.0-1",
    "gunicorn": "23.0.0-1", "perl": "5.40.1-6", "nano": "8.4-1",
    "vim": "2:9.1.1230-2", "rsync": "3.4.1+ds1-5", "sudo": "1.9.16p2-3",
}


PACKAGES.update(inventory.VERSIONS)


# Idle kernel threads of a one-CPU virtual machine. They use no memory.
KERNEL = ("pool_workqueue_release kworker/R-rcu_gp kworker/R-sync_wq kworker/R-slub_flushwq kworker/R-netns "
          "kworker/0:0H-events_highpri kworker/R-mm_percpu_wq rcu_tasks_kthread rcu_tasks_rude_kthread "
          "rcu_tasks_trace_kthread ksoftirqd/0 rcu_preempt rcu_exp_par_gp_kthread_worker/0 rcu_exp_gp_kthread_worker "
          "migration/0 idle_inject/0 cpuhp/0 kdevtmpfs kworker/R-inet_frag_wq kauditd khungtaskd oom_reaper "
          "kworker/R-writeback kcompactd0 ksmd khugepaged kworker/R-kintegrityd kworker/R-kblockd kworker/R-blkcg_punt_bio "
          "irq/9-acpi kworker/R-tpm_dev_wq kworker/R-edac-poller kworker/R-devfreq_wq kswapd0 kworker/R-kthrotld "
          "kworker/R-acpi_thermal_pm hwrng kworker/R-mld kworker/R-ipv6_addrconf kworker/R-kstrp scsi_eh_0 "
          "kworker/R-scsi_tmf_0 jbd2/vda1-8 kworker/R-ext4-rsv-conversion").split()


def failed_logins(boot, host):
    """Invented background noise, as on any server with SSH open. Documentation addresses only."""
    pick = random.Random(1)
    names = ("admin", "test", "user", "oracle", "debian", "git", "ftpuser", "guest", "support", "hadoop")
    lines, at = [], boot+timedelta(minutes=6)
    while len(lines) < 190:
        at += timedelta(seconds=pick.randint(600, 9000))
        if at > boot+timedelta(days=8):
            break
        ip = f"{pick.choice(('203.0.113', '198.51.100'))}.{pick.randint(2, 250)}"
        pid, port, name = pick.randint(2100, 27900), pick.randint(32800, 60900), pick.choice(names)
        tag = f"{at:%Y-%m-%dT%H:%M:%S}+00:00 {host} sshd-session[{pid}]:"
        if pick.random() < .5:
            lines.append(f"{tag} Failed password for root from {ip} port {port} ssh2")
        else:
            lines += [f"{tag} Invalid user {name} from {ip} port {port}", f"{tag} Failed password for invalid user {name} from {ip} port {port} ssh2"]
    return "\n".join(lines)


def processes(start, ram_kib, app="orders"):
    rows = [
        (1, 0, "root", "/sbin/init"), (2, 0, "root", "[kthreadd]"),
        (184, 1, "root", "/usr/lib/systemd/systemd-journald"),
        (221, 1, "root", "/usr/lib/systemd/systemd-udevd"),
        (389, 1, "root", "/usr/sbin/cron -f"),
        (421, 1, "root", "/usr/sbin/sshd -D"),
        (445, 1, "postgres", "/usr/lib/postgresql/17/bin/postgres -D /var/lib/postgresql/17/main"),
        (452, 445, "postgres", "postgres: 17/main: checkpointer"),
        (453, 445, "postgres", "postgres: 17/main: background writer"),
        (454, 445, "postgres", "postgres: 17/main: walwriter"),
        (510, 1, "deploy", "/usr/bin/python3 /usr/bin/gunicorn -b 127.0.0.1:8000 orders:app"),
        (513, 510, "deploy", "gunicorn: worker [orders:app]"),
        (532, 1, "root", "nginx: master process /usr/sbin/nginx"),
        (533, 532, "www-data", "nginx: worker process"),
    ]
    rows[2:2] = [(3+i, 2, "root", f"[{name}]") for i, name in enumerate(KERNEL)]
    result = []
    for pid, parent, user, cmd in rows:
        rss = 0 if pid == 2 or parent == 2 else 5242880
        result.append(dict(PID=pid, PPID=parent, USER=user, COMMAND=cmd.replace("orders", app),
                           START=start, STAT=("I" if "kworker/" in cmd or "rcu_" in cmd else "S") if parent else "Ss", RSS=rss,
                           VSZ=67108864 if rss else 0, MEM=100 * rss / (1024 * ram_kib)))
    return result


def files(boot, host):
    mounts = "proc /proc proc rw,nosuid,nodev,noexec 0 0\n/dev/vda1 / ext4 rw,relatime 0 0"
    data = {
        "etc/hostname": host, "etc/hosts": f"127.0.0.1 localhost\n127.0.1.1 {host}\n::1 localhost ip6-localhost",
        "etc/debian_version": "13.0", "etc/issue": r"Debian GNU/Linux 13 \n \l",
        "etc/issue.net": "Debian GNU/Linux 13", "etc/machine-id": MACHINE,
        "etc/timezone": "Etc/UTC", "etc/default/locale": "LANG=C.UTF-8",
        "etc/motd": "Debian GNU/Linux comes with ABSOLUTELY NO WARRANTY, to the extent permitted by applicable law.",
        "etc/resolv.conf": "nameserver 192.0.2.1", "etc/fstab": "/dev/vda1 / ext4 defaults,errors=remount-ro 0 1",
        "etc/network/interfaces": "auto lo\niface lo inet loopback\nsource /etc/network/interfaces.d/*",
        "etc/network/interfaces.d/50-cloud-init": f"auto eth0\niface eth0 inet static\n address {IP}/24\n gateway 192.0.2.1",
        "etc/apt/sources.list": "deb http://deb.debian.org/debian trixie main\ndeb http://deb.debian.org/debian-security trixie-security main",
        "etc/cloud/cloud.cfg": "preserve_hostname: false\ndatasource_list: [ DigitalOcean, None ]",
        "var/lib/cloud/data/instance-id": "670013429", "var/lib/cloud/instance/datasource": "DataSourceDigitalOcean",
        "var/log/cloud-init.log": f"{boot:%Y-%m-%d %H:%M:%S},125 - stages.py[INFO]: Loaded datasource DataSourceDigitalOcean",
        "var/log/cloud-init-output.log": f"Cloud-init v. 25.1.4 finished at {boot:%a, %d %b %Y %H:%M:%S} +0000. Datasource DataSourceDigitalOcean. Up 9.12 seconds",
        "proc/cpuinfo": f"""processor	: 0
vendor_id	: GenuineIntel
cpu family	: 6
model		: 85
model name	: {MODEL}
stepping	: 4
cpu MHz		: 2394.454
cache size	: 16384 KB
physical id	: 0
siblings	: 1
core id		: 0
cpu cores	: 1
flags		: fpu vme de pse tsc msr pae mce cx8 apic sep mtrr pge cmov pat mmx fxsr sse sse2 ht syscall nx lm constant_tsc ssse3 sse4_1 sse4_2 aes avx hypervisor avx2
bogomips	: 4788.90
address sizes	: 46 bits physical, 48 bits virtual""",
        "proc/meminfo": """MemTotal:        1003520 kB
MemFree:          126976 kB
MemAvailable:     568320 kB
Buffers:           32768 kB
Cached:           419840 kB
SwapCached:            0 kB
Active:           401408 kB
Inactive:         344064 kB
SwapTotal:             0 kB
SwapFree:              0 kB
Shmem:             12288 kB
SReclaimable:      40960 kB
HugePages_Total:       0
HugePages_Free:        0
Hugepagesize:       2048 kB""",
        "proc/cmdline": "root=/dev/vda1 ro console=tty0 console=ttyS0,115200n8",
        "proc/loadavg": "0.00 0.00 0.00 1/83 28105", "proc/mounts": mounts, "etc/mtab": mounts,
        "proc/partitions": "major minor  #blocks  name\n\n 252  0  31457280 vda\n 252  1  31456256 vda1",
        "proc/net/arp": "IP address       HW type     Flags       HW address            Mask     Device\n192.0.2.1        0x1         0x2         02:00:00:00:00:01     *        eth0",
        "proc/net/route": "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\neth0 00000000 010200C0 0003 0 0 0 00000000 0 0 0\neth0 000200C0 00000000 0001 0 0 0 00FFFFFF 0 0 0",
        "sys/devices/system/cpu/online": "0", "sys/block/vda/size": "62914560",
        "sys/class/net/eth0/address": "02:00:00:00:00:14",
        "dev/vda": "", "dev/vda1": "",
        "var/lib/dpkg/status": "\n\n".join(f"Package: {p}\nStatus: install ok installed\nArchitecture: amd64\nVersion: {v}" for p,v in PACKAGES.items()),
        "var/spool/cron/crontabs/root": CRON,
    }
    data.update({
        "usr/lib/os-release": 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nNAME="Debian GNU/Linux"\nVERSION_ID="13"\nVERSION="13 (trixie)"\nVERSION_CODENAME=trixie\nID=debian',
        "etc/nsswitch.conf": "passwd: files systemd\ngroup: files systemd\nhosts: files dns",
        "etc/shells": "/bin/sh\n/bin/bash\n/usr/bin/bash\n/bin/dash",
        "etc/sudoers": "root ALL=(ALL:ALL) ALL\n%sudo ALL=(ALL:ALL) ALL\n@includedir /etc/sudoers.d",
        "etc/ssh/ssh_config": "Include /etc/ssh/ssh_config.d/*.conf\nHost *\n    SendEnv LANG LC_*",
        "etc/profile": "export PATH USER LOGNAME HOME SHELL",
        "etc/bash.bashrc": '[ -z "$PS1" ] && return',
        "etc/login.defs": "PASS_MAX_DAYS 99999\nPASS_MIN_DAYS 0\nUID_MIN 1000\nUID_MAX 60000",
        "etc/ld.so.conf": "include /etc/ld.so.conf.d/*.conf",
        "etc/mailname": host,
        "root/.profile": "if [ -f ~/.bashrc ]; then . ~/.bashrc; fi",
        "root/.bashrc": "alias ls='ls --color=auto'\nalias ll='ls -l'",
        "proc/filesystems": "nodev\tsysfs\nnodev\ttmpfs\nnodev\tproc\n\text4\nnodev\tcgroup2",
        "proc/stat": f"cpu  91921 0 38103 70040000 920 0 582 0 0 0\ncpu0 91921 0 38103 70040000 920 0 582 0 0 0\nbtime {int(boot.timestamp())}\nprocesses 28104\nprocs_running 1\nprocs_blocked 0",
        "sys/devices/system/cpu/present": "0", "sys/devices/system/cpu/possible": "0",
        "sys/devices/system/cpu/cpu0/topology/core_id": "0",
        "sys/class/block/vda/size": "62914560", "sys/class/block/vda1/size": "62912512",
    })
    for prefix in ("sys/class/dmi/id", "sys/devices/virtual/dmi/id"):
        for key, value in {"sys_vendor":"DigitalOcean", "product_name":"Droplet",
                           "bios_vendor":"SeaBIOS", "product_serial":"670013429",
                           "board_vendor":"DigitalOcean"}.items():
            data[f"{prefix}/{key}"] = value
    inventory.hardware(data)
    return data


def answers(host, kernel, boot, app="orders"):
    packages = "".join(f"ii  {p:<36} {v:<24} amd64  {p}\n" for p,v in PACKAGES.items())
    addr = f"""1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 state UNKNOWN
    link/loopback 00:00:00:00:00:00 brd 00:00:00:00:00:00
    inet 127.0.0.1/8 scope host lo
    inet6 ::1/128 scope host
2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 state UP
    link/ether 02:00:00:00:00:14 brd ff:ff:ff:ff:ff:ff
    inet {IP}/24 brd 192.0.2.255 scope global eth0
       valid_lft forever preferred_lft forever"""
    disk = """Filesystem      1K-blocks    Used Available Use% Mounted on
udev               484352       0    484352   0% /dev
tmpfs              100352     852     99500   1% /run
/dev/vda1        30822400 6324224  22957056  22% /
tmpfs              501760       0    501760   0% /dev/shm"""
    human = """Filesystem      Size  Used Avail Use% Mounted on
udev            473M     0  473M   0% /dev
tmpfs            98M  852K   98M   1% /run
/dev/vda1        30G  6.1G   22G  22% /
tmpfs           490M     0  490M   0% /dev/shm"""
    table = {}

    def add(keys, text):
        for key in keys.split("|"):
            table[key] = text.rstrip("\n") + "\n"

    add("hostnamectl|hostnamectl status", f""" Static hostname: {host}
       Icon name: computer-vm
         Chassis: vm
      Machine ID: {MACHINE}
  Virtualization: kvm
Operating System: Debian GNU/Linux 13 (trixie)
          Kernel: Linux {kernel}
    Architecture: x86-64
 Hardware Vendor: DigitalOcean
  Hardware Model: Droplet""")
    add("hostnamectl --static|hostnamectl hostname", host)
    add("hostname -I", IP)
    add("hostname -d|dnsdomainname", "")
    add("domainname", "(none)")
    add("systemd-detect-virt|systemd-detect-virt --vm", "kvm")
    add("dmidecode -s system-manufacturer", "DigitalOcean")
    add("dmidecode -s system-product-name", "Droplet")
    add("dmidecode|dmidecode -t system|dmidecode -t 1", "System Information\n Manufacturer: DigitalOcean\n Product Name: Droplet\n Serial Number: 670013429")
    add("arch", "x86_64")
    add("getconf GNU_LIBC_VERSION", "glibc 2.41")
    add("gcc --version", "gcc (Debian 14.2.0-19) 14.2.0")
    add("python --version|python -V", "Python 3.13.5")
    add("uname --processor|uname --hardware-platform", "unknown")
    add("uname -p|uname -i", "unknown")
    add("lscpu", f"""Architecture:                         x86_64
CPU op-mode(s):                       32-bit, 64-bit
Byte Order:                           Little Endian
CPU(s):                               1
On-line CPU(s) list:                  0
Vendor ID:                            GenuineIntel
Model name:                           {MODEL}
Thread(s) per core:                   1
Core(s) per socket:                   1
Socket(s):                            1
Hypervisor vendor:                    KVM
Virtualization type:                  full""")
    add("getconf _NPROCESSORS_ONLN|getconf _NPROCESSORS_CONF", "1")
    add("getconf LONG_BIT", "64")
    add("getconf PAGESIZE|getconf PAGE_SIZE", "4096")
    add("free -h|free --human", "               total        used        free      shared  buff/cache   available\nMem:           980Mi       425Mi       124Mi        12Mi       482Mi       555Mi\nSwap:             0B          0B          0B")
    add("df|df -k", disk)
    add("df -h|df -H|df --human-readable", human)
    add("lsblk|lsblk -a", "NAME   MAJ:MIN RM SIZE RO TYPE MOUNTPOINTS\nvda    252:0    0  30G  0 disk\n└─vda1 252:1    0  30G  0 part /")
    add("lsblk -f", "NAME   FSTYPE FSVER LABEL UUID                                 FSAVAIL FSUSE% MOUNTPOINTS\nvda\n└─vda1 ext4   1.0         85015118-b76a-49dc-8ceb-ee1b43e971ad     22G    22% /")
    add("mount", "/dev/vda1 on / type ext4 (rw,relatime)\nproc on /proc type proc (rw,nosuid,nodev,noexec)")
    add("ip addr|ip a|ip addr show|ip address|ip address show|ip a s", addr)
    add("ip addr show eth0|ip a show eth0", addr[addr.index("2: eth0"):])
    add("ip route|ip r|ip route show", f"default via 192.0.2.1 dev eth0\n192.0.2.0/24 dev eth0 proto kernel scope link src {IP}")
    add("ifconfig|ifconfig -a", f"eth0: flags=4163<UP,BROADCAST,RUNNING,MULTICAST> mtu 1500\n        inet {IP} netmask 255.255.255.0 broadcast 192.0.2.255\n        ether 02:00:00:00:00:14\nlo: flags=73<UP,LOOPBACK,RUNNING> mtu 65536\n        inet 127.0.0.1 netmask 255.0.0.0")
    add("dpkg -l|dpkg --list|dpkg-query -l", "||/ Name                                 Version                  Architecture Description\n"+packages)
    add("dpkg-query -W|dpkg-query --show", "\n".join(f"{p}\t{v}" for p,v in PACKAGES.items()))
    add("apt list --installed", "Listing... Done\n"+"\n".join(f"{p}/stable,now {v} amd64 [installed]" for p,v in PACKAGES.items()))
    add("dpkg --print-architecture", "amd64")
    add("cloud-init status", "status: done")
    add("cloud-id", "digitalocean")
    add("uptime -s", boot.strftime("%Y-%m-%d %H:%M:%S"))
    add("lsb_release -a", "Distributor ID:\tDebian\nDescription:\tDebian GNU/Linux 13 (trixie)\nRelease:\t13\nCodename:\ttrixie")
    for flag, row in zip("idrc", table["lsb_release -a"].splitlines()):
        add("lsb_release -"+flag, row)
    add("locale", 'LANG=C.UTF-8\nLC_CTYPE="C.UTF-8"\nLC_TIME="C.UTF-8"\nLC_ALL=')
    add("crontab -l|crontab -u root -l", CRON)
    add("python3 -V|python3 --version", "Python 3.13.5")
    add("ssh -V", "OpenSSH_10.0p2 Debian-7+deb13u4, OpenSSL 3.5.1 1 Jul 2025")
    add("openssl version", "OpenSSL 3.5.1 1 Jul 2025")
    add("bash --version", "GNU bash, version 5.2.37(1)-release (x86_64-pc-linux-gnu)")
    add("systemctl --version", "systemd 257 (257.7-1)")
    add("nginx -v", "nginx version: nginx/1.26.3")
    add("psql --version", "psql (PostgreSQL) 17.5")
    add("git --version", "git version 2.47.3")
    add("dpkg --version", "Debian 'dpkg' package management program version 1.22.21 (amd64).")
    add("apt --help", "apt 3.0.3 (amd64)\nUsage: apt [options] command")
    add("curl --version", "curl 8.14.1 (x86_64-pc-linux-gnu) libcurl/8.14.1 OpenSSL/3.5.1")
    add("wget --version", "GNU Wget 1.25.0 built on linux-gnu.")
    add("perl --version|perl -v", "This is perl 5, version 40, subversion 1 (v5.40.1) built for x86_64-linux-gnu-thread-multi")
    add("vi --version|vim --version", "VIM - Vi IMproved 9.1")
    add("nano --version", " GNU nano, version 8.4")
    add("rsync --version", "rsync  version 3.4.1  protocol version 32")
    add("dmesg", f"[    0.000000] Linux version {kernel}\n[    0.000000] DMI: DigitalOcean Droplet\n[    0.000000] Hypervisor detected: KVM\n[    0.432104] virtio_blk virtio0: [vda] 62914560 512-byte logical blocks (32.2 GB/30.0 GiB)\n[    0.441321]  vda: vda1")
    units = {
        "cron": ("running", "cron"),
        "nginx": ("running", "nginx"),
        app: ("running", app),
        "postgresql": ("exited", "PostgreSQL RDBMS"),
        "postgresql@17-main": ("running", "PostgreSQL Cluster 17-main"),
        "ssh": ("running", "OpenBSD Secure Shell server"),
    }
    add("systemctl list-units --type=service", "\n".join(
        f"{unit}.service loaded active {state} {desc}" for unit, (state, desc) in units.items()))
    for unit, (state, desc) in units.items():
        for verb, result in {
            "is-active": "active",
            "status": f"● {unit}.service - {desc}\n     Loaded: loaded (enabled)\n     Active: active ({state}) since {boot:%a %Y-%m-%d %H:%M:%S} UTC",
            "show": f"Id={unit}.service\nDescription={desc}\nLoadState=loaded\nActiveState=active\nSubState={state}",
        }.items():
            add(f"systemctl {verb} {unit}|systemctl {verb} {unit}.service", result)
    for mode in ("", "n", "nn"):
        rows = []
        for slot, kind, vendor, device, desc, driver in inventory.PCI:
            ids = f"{vendor}:{device}"
            label = {"": desc, "n": f"{kind}: {ids}", "nn": f"{desc} [{ids}]"}[mode]
            rows.append(f"{slot} {label}")
            if driver:
                add(f"driver {slot}", f"\tKernel driver in use: {driver}")
        add("lspci" + (" -"+mode if mode else ""), "\n".join(rows))
    add("journalctl", "\n".join(f"{boot:%b %d %H:%M:%S} {host} systemd[1]: Started {unit}.service."
                                for unit in units))
    add("systemd-analyze", "Startup finished in 2.113s (kernel) + 7.007s (userspace) = 9.120s")
    add("loginctl", "SESSION UID USER SEAT TTY\n      1   0 root -    pts/0")
    add("timedatectl", "Time zone: Etc/UTC (UTC, +0000)\nSystem clock synchronized: yes\nNTP service: active")
    add("findmnt", "TARGET SOURCE    FSTYPE OPTIONS\n/      /dev/vda1 ext4   rw,relatime\n└─/proc proc     proc   rw,nosuid,nodev,noexec")
    add("blkid", '/dev/vda1: UUID="85015118-b76a-49dc-8ceb-ee1b43e971ad" TYPE="ext4"')
    add("lsns", "        NS TYPE   NPROCS PID USER COMMAND\n4026531836 pid        18   1 root /sbin/init")
    add("lsipc", "RESOURCE DESCRIPTION LIMIT USED USE%\nMSGMNI   Message queues 32000 0 0.00%")
    add("lslogins", "UID USER   PROC\n  0 root     10")
    add("prlimit", "RESOURCE DESCRIPTION SOFT HARD UNITS\nNOFILE   max number of open files 1024 524288 files")
    add("sysctl -a", f"kernel.hostname = {host}\nkernel.osrelease = {kernel}\nnet.ipv4.ip_forward = 0\nvm.swappiness = 60")
    add("sudo -V|sudo --version", "Sudo version 1.9.16p2")
    add("locale -a", "C\nC.utf8\nPOSIX")
    add("nginx -t", "nginx: the configuration file /etc/nginx/nginx.conf syntax is ok\nnginx: configuration file /etc/nginx/nginx.conf test is successful")
    add("apt --version|apt-cache --version|apt-mark --version", "apt 3.0.3 (amd64)")
    add("gunicorn --version", "gunicorn (version 23.0.0)")
    add("ip -V", "ip utility, iproute2-6.15.0")
    add("ss --version|ss -V", "ss utility, iproute2-6.15.0")
    add("netstat --version|netstat -V", "net-tools 2.10")
    add("udevadm --version", "257")
    add("lsmod --version|modinfo --version", "kmod version 34.2")
    add("dpkg-query --version", "Debian 'dpkg-query' package management program query tool version 1.22.21 (amd64).")
    for tool in ("arch", "numfmt", "df", "stat", "tty", "nproc", "uname"):
        add(tool+" --version", f"{tool} (GNU coreutils) 9.7")

    return table


def finish(commands, dirs, metadata, links, contents, boot, host, release, home=None):
    if home:
        home.prepare(dirs, metadata, links, contents, commands)
    inventory.prune(dirs, metadata, links, contents)
    modules = (line.split() for line in contents["/proc/modules"].splitlines())
    commands["lsmod"] = "Module                  Size  Used by\n" + "".join(
        f"{m[0]:<22}{m[1]:>6}  {m[2]}\n" for m in modules)
    for name, path in inventory.PATHS.items():
        commands["path "+name] = path
    # Index both directions from the same installed paths. Keep discovery
    # independent of dispatch so seed commands still use the engine.
    owners = {}
    for directory, tools in (("/usr/bin", inventory.SEED_TOOLS),
                             ("/usr/sbin", inventory.SEED_SBIN), ("", inventory.TOOLS)):
        for package, programs in tools.items():
            for name in programs.split():
                path = directory+"/"+name if directory else inventory.PATHS[name]
                if path in owners or package not in PACKAGES:
                    raise ValueError(f"Invalid package mapping: {package} {path}")
                owners[path] = package
    files = {package: ["/."] for package in PACKAGES}
    for directory in ("/usr/bin", "/usr/sbin"):
        for name in sorted(dirs[directory]):
            path = directory+"/"+name
            package = owners[path]
            commands["installed "+name] = path
            commands["owner "+path] = package
            files[package].append(path)
    for package, paths in files.items():
        commands["files "+package] = "\n".join(paths) + "\n"
    for key in list(commands):
        if key.split(" ")[0] == "php":
            del commands[key]
    # The seed has symlinks for some of our generated regular files.
    for path in contents:
        links.pop(path, None)
    for path in ("/sys/class/dmi", "/sys/class/dmi/id", "/sys/class/net/eth0",
                 "/sys/block/vda", "/sys/class/block/vda", "/sys/class/block/vda1"):
        links.pop(path, None)
    for directory in ("/usr/bin", "/usr/sbin", "/usr/local/bin"):
        metadata[directory] = [r.replace("\t-rw-r--r--\t", "\t-rwxr-xr-x\t") for r in metadata[directory]]
    obsolete = ("/sys/block/vdb", "/sys/class/block/vdb", "/proc/969/")
    stale_names = ("vdb", "sdb", "hd", "sr0", "eth1", "ens", "enp")
    if home:
        stale_names += ("vda",)
    else:
        obsolete += ("/sys/devices/system/cpu/cpu1", "/sys/devices/system/cpu/cpu2")
        stale_names += ("cpu1", "cpu2", "sda")
    for group in (dirs, links, metadata, contents):
        for key in list(group):
            if key.startswith(obsolete):
                del group[key]
    for directory, items in dirs.items():
        if directory in ("/dev", "/sys/block", "/sys/class/block", "/sys/class/net", "/proc", "/sys/devices/system/cpu"):
            def stale(name):
                return (name.startswith(stale_names)
                        or directory == "/proc" and name.isdigit())
            items[:] = [n for n in items if not stale(n)]
            metadata[directory] = [r for r in metadata.get(directory, []) if not stale(r.split("\t")[0])]
    table = answers(host, release, boot, "recipes" if home else "orders")
    if home:
        home.answers(table, host, release)
    # Only virtual nodes. Use the same major/minor pairs as the final lsblk view.
    devices = {"null": (1, 3), "zero": (1, 5), "full": (1, 7),
               "random": (1, 8), "urandom": (1, 9), "tty": (5, 0)}
    for line in table["lsblk"].splitlines()[1:]:
        name, numbers = line.split()[:2]
        devices[name.lstrip("└─")] = tuple(map(int, numbers.split(":")))
    for name, (major, minor) in devices.items():
        block = name.startswith(("sda", "vda"))
        mode, group, gid, bits = ("brw-rw----", "disk", 6, "660") if block else ("crw-rw-rw-", "root", 0, "666")
        path = "/dev/" + name
        contents[path] = ""
        if name not in dirs["/dev"]:
            dirs["/dev"].append(name)
        commands["device "+path] = f"{mode} {group} {gid} {bits} {major} {minor} {major:x} {minor:x}"
    for key, text in table.items():
        commands["cloud "+key if " " in key else key] = text
        if key.endswith((" --version", " --help")):
            commands[key] = text


def replace(path, anchor, value):
    text = path.read_text()
    if text.count(anchor) != 1:
        raise ValueError(f"Unexpected engine layout: {path} {anchor}")
    path.write_text(text.replace(anchor, value))


def stage(root, site=HERE):
    home = None
    if site != HERE:
        sys.path.insert(0, str(site))
        import mini as home
        home.configure(inventory, PACKAGES)
    config = tomllib.loads((site/"site.toml").read_text())
    host = config["honeypot"]["hostname"]
    release = config["shell"]["kernel_version"]
    boot = (datetime.now(timezone.utc)-timedelta(days=8, hours=3)).replace(microsecond=0)
    fs = root.parent/"honeyfs"
    data = files(boot, host)
    data["proc/version"] = f"Linux version {release} (debian-kernel@lists.debian.org) {config['shell']['kernel_build_string']}"
    for path in inventory.PATHS.values():
        data[path.lstrip("/")] = ""
    for path in (HERE/"bait").rglob("*"):
        if path.is_file() and not path.is_symlink() and not path.name.startswith(".env") and "__pycache__" not in path.parts:
            data[path.relative_to(HERE/"bait").as_posix()] = path.read_text()
    if home:
        home.files(data, boot, host, site)
    else:
        data["var/log/auth.log"] += failed_logins(boot, host)
    ram_kib = int(data["proc/meminfo"].split()[1])
    for name, value in data.items():
        if home:
            # PCI addresses cannot be host filenames on Windows.
            name = name.replace(":", "@colon@")
        path = fs/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value.replace("@BOOT@", boot.strftime("%Y-%m-%dT%H:%M:%S+00:00"))
                        .replace("@DAY@", (boot+timedelta(days=7)).strftime("%d/%b/%Y")).rstrip()+"\n", newline="\n")
        stamp = boot + (timedelta(days=7) if "@DAY@" in value else timedelta())
        os.utime(path, (stamp.timestamp(), stamp.timestamp()))
    # Use the engine's process generator for ps, top, pgrep and /proc/PID.
    image = root/"tools/image.py"
    setup = "    import mini\n    mini.configure(cloud.inventory, cloud.PACKAGES)\n" if home else ""
    app = "recipes" if home else "orders"
    replace(image, '    processes = json.loads((DATA / "cmdoutput.json").read_bytes())["command"]["ps"]',
            f'    import cloud\n    boot = cloud.datetime.fromisoformat("{boot.isoformat()}")\n'
            + setup + f'    processes = cloud.processes(boot.strftime("%b%d"), {ram_kib}, "{app}")')
    anchor = '    for name, data in (("image_dir",'
    replace(image, anchor, f'    cloud.finish(commands, dirs, metadata, links, contents, boot, "{host}", "{release}", {"mini" if home else "None"})\n'+anchor)
    profile = root/"src/profile.blood"
    replace(profile, "priv fn site_init(mut s: Session) { }", f'''priv fn site_init(mut s: Session) {{
    s.fs.host = HostProfile {{ name: "{host}", release: "{release}", build: "{config['shell']['kernel_build_string']}" }}
    s.boot_text = "{boot:%a %b} {boot.day:2} {boot:%H:%M:%S %Y}"
    s.vars.push(VFile {{ path: "LANG", data: "C.UTF-8" }})
    s.vars.push(VFile {{ path: "TERM", data: "xterm-256color" }})
}}''')
    replace(profile, "priv fn site_cache(s: Session, line: str) -> Option<Reply> { .None }",
            (HERE/"cache.blood.in").read_text())
    # Keep a single boot instant over reconnects, including after a build is copied.
    clock = root/"src/commands/process.blood"
    replace(clock, "    let seconds = s.fs.host.uptime + s.fs.host.elapsed",
            f'''    let epoch = ns / 1000000000
    if epoch >= {int(boot.timestamp())} {{
        s.fs.host.uptime = (epoch - {int(boot.timestamp())}).to_u64()
        s.fs.host.elapsed = 0
    }}
    s.login_text = std.time.format_civil(std.time.utc(std.time.Timestamp {{ ns: s.login_ns }}), "%a %b %e %H:%M")
    let seconds = s.fs.host.uptime + s.fs.host.elapsed''')
    # The three session rows are appended by the engine after the image rows.
    for vsz, rss in ((14904, 8960), (8168, 4864), (10512, 4096)):
        columns = f"{vsz:7} {rss:5}"
        replace(clock, "0.1" + columns, f"{100*rss/ram_kib:.1f}" + columns)
    top = root/"src/commands/top.blood"
    percentages = ", ".join(f'"{100*rss/ram_kib:.1f}"' for rss in (8960, 4864, 5248))
    replace(top, "    let mem = [", f"    let percent = [{percentages}]\n    let mem = [")
    replace(top, "$state   0.0   0.1", "$state   0.0   ${percent[i]}")
    integrate(root, home)
    if home:
        home.integrate(root, replace, site)
    packages = root/"src/commands/packages.blood"
    replace(packages, "_i386.deb", "_amd64.deb")



def integrate(root, home):
    src = root/"src"
    cmds = src/"commands"
    replace(src/"shell.blood", '    if cmd == "type" && n == 2', '''    if cmd == "php" { return .None }
    if cloud_program(s, words, input) is .Some(reply) { return .Some(reply) }
    if cmd == "type" && n == 2''')
    replace(cmds/"terminal.blood", '        "php" => w.len() == 1,', '')
    replace(cmds/"builtins.blood", '        else if name.contains("/") {', r'''        else if image_command("installed $name") is .Some(path) { out.push("$path\n") }
        else if name.contains("/") {''')
    replace(cmds/"builtins.blood", 'path == "/usr/bin/$leaf"', 'path == "/usr/bin/$leaf" || path == "/usr/sbin/$leaf"')
    replace(cmds/"displays.blood", 'if w.contains("-6")', 'if flags.contains("6")')
    replace(cmds/"displays.blood", '            for family in ["tcp", "tcp6"] {', r'''            if !flags.contains("6") {
                for endpoint in ["0.0.0.0:80", "127.0.0.1:8000", "127.0.0.1:5432"] {
                    if ss { text.push("tcp   LISTEN 0      128    $endpoint       0.0.0.0:*\n") }
                    else { text.push("tcp        0      0 $endpoint            0.0.0.0:*               LISTEN\n") }
                }
            }
            for family in ["tcp", "tcp6"] {''')
    replace(cmds/"host.blood", '    let h = fs.host', '''    let h = fs.host
    let seconds = h.uptime + h.elapsed
    let idle = seconds - std.num.min(seconds, 1315)
    if path == "/proc/stat" {
        let cpu = "91921 0 38103 ${idle}00 920 0 556 0 0 0"
        let text = "cpu  $cpu\\ncpu0 $cpu\\n"
        for line in (image_content(path) ?? "").lines() {
            if !line.starts_with("cpu") { text.push("$line\\n") }
        }
        return .Some(text)
    }''')
    replace(cmds/"host.blood", '${h.uptime+h.elapsed}.00 ${h.uptime+h.elapsed}.00', '$seconds.${10 + fs.process.pid % 89} $idle.${10 + fs.process.pid % 83}')
    # Only the droplet has a fixed address behind a relay.
    if not home:
        replace(src/"main.blood", 's.local_text = policy.local_address.clone()', f's.local_text = "{IP}"')
    replace(src/"config/local.blood", '    site: SiteSettings', '    public_keys: str = ""\n    site: SiteSettings')
    replace(src/"main.blood", '            policy.session = id.clone()', '''            policy.public_keys = std.sys.Env.var("COWRIE_PUBLIC_KEYS") ?? ""
            policy.session = id.clone()''')
    replace(src/"main.blood", '    s.peer_port = "${policy.peer_port}"', '''    s.peer_port = "${policy.peer_port}"
    cloud_keys(mut s, policy.public_keys)
    cloud_tcp(mut s)''')

if __name__ == "__main__":
    stage(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else HERE)
