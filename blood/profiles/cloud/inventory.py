"""Installed profile tools and the virtual PCI bus."""
TOOLS = {
    "file": "file", "systemd": "systemctl journalctl systemd-analyze loginctl timedatectl hostnamectl systemd-detect-virt",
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
# Additional binaries inherited from the Cowrie filesystem. These use the
# engine dispatcher, independently of the profile-specific tool handlers.
SEED_TOOLS = {
    "apt": "apt-cdrom apt-config apt-get apt-key",
    "bash": "bashbug clear_console rbash",
    "bsdutils": "logger renice script scriptlive scriptreplay utmpdump wall",
    "coreutils": "[ b2sum base32 base64 basename basenc cat chcon chgrp chmod chown cksum comm cp csplit "
                  "cut date dd dir dircolors dirname du echo env expand expr factor false fmt fold groups "
                  "head hostid id install join link ln logname ls md5sum md5sum.textutils mkdir mkfifo "
                  "mknod mktemp mv nice nl nohup od paste pathchk pinky pr printenv printf ptx pwd readlink "
                  "realpath rm rmdir runcon seq sha1sum sha224sum sha256sum sha384sum sha512sum shred shuf "
                  "sleep sort split stdbuf stty sum sync tac tail tee test timeout touch tr true truncate "
                  "tsort unexpand uniq unlink users vdir wc who whoami yes",
    "dash": "dash sh",
    "debconf": "debconf debconf-apt-progress debconf-communicate debconf-copydb debconf-escape "
                "debconf-set-selections debconf-show",
    "debianutils": "ischroot run-parts savelog tempfile which which.debianutils",
    "diffutils": "cmp diff diff3 sdiff",
    "dpkg": "dpkg-deb dpkg-divert dpkg-maintscript-helper dpkg-realpath dpkg-split dpkg-statoverride "
             "dpkg-trigger update-alternatives",
    "e2fsprogs": "chattr lsattr",
    "findutils": "find xargs",
    "gpgv": "gpgv",
    "grep": "egrep fgrep grep rgrep",
    "gzip": "gunzip gzexe gzip uncompress zcat zcmp zdiff zegrep zfgrep zforce zgrep zless zmore znew",
    "hostname": "dnsdomainname domainname nisdomainname ypdomainname",
    "init-system-helpers": "deb-systemd-helper deb-systemd-invoke",
    "libc-bin": "iconv ld.so ldd localedef pldd tzselect zdump",
    "login": "faillog lastlog login newgrp sg",
    "mawk": "awk mawk nawk",
    "mount": "umount",
    "ncurses-bin": "captoinfo clear infocmp infotocap reset tabs tic toe tput tset",
    "openssh-client": "scp sftp slogin ssh-add ssh-agent ssh-argv0 ssh-copy-id ssh-keygen ssh-keyscan",
    "passwd": "chage chfn chsh expiry gpasswd passwd",
    "perl": "perl5.36.0",
    "procps": "kill pgrep pidwait pkill pmap ps pwdx skill slabtop snice tload top vmstat w watch",
    "python3": "pdb3 pdb3.11 py3clean py3compile py3versions pydoc3 pydoc3.11 pygettext3 pygettext3.11 "
                "python3.11",
    "sed": "sed",
    "sensible-utils": "select-editor sensible-browser sensible-editor sensible-pager",
    "sysvinit-utils": "pidof",
    "tar": "tar",
    "ucf": "lcf ucf ucfq ucfr",
    "util-linux": "addpart choom chrt delpart fallocate fincore flock getopt hardlink i386 ionice ipcmk "
                   "ipcrm ipcs linux32 linux64 lsfd lsirq lslocks lsmem mcookie mesg more mountpoint namei "
                   "nsenter pager partx rename.ul resizepart rev setarch setpriv setsid setterm su taskset "
                   "uclampset unshare wdctl whereis x86_64",
    "vim": "editor ex helpztags rview rvim view vim.basic vimdiff vimtutor",
    "wtmpdb": "last lastb",
}
SEED_SBIN = {
    "adduser": "addgroup adduser delgroup deluser",
    "base-passwd": "update-passwd",
    "coreutils": "chroot",
    "debconf": "dpkg-preconfigure dpkg-reconfigure",
    "debianutils": "add-shell installkernel remove-shell update-shells",
    "dpkg": "dpkg-fsys-usrunmess start-stop-daemon",
    "e2fsprogs": "badblocks debugfs dumpe2fs e2freefrag e2fsck e2image e2label e2mmpstatus e2scrub "
                  "e2scrub_all e2undo e4crypt e4defrag filefrag fsck.ext2 fsck.ext3 fsck.ext4 mke2fs "
                  "mkfs.ext2 mkfs.ext3 mkfs.ext4 mklost+found resize2fs tune2fs",
    "init-system-helpers": "invoke-rc.d policy-rc.d service update-rc.d",
    "libc-bin": "iconvconfig ldconfig zic",
    "libpam-modules-bin": "faillock mkhomedir_helper pam_namespace_helper pam_timestamp_check pwhistory_helper "
                           "unix_chkpwd unix_update",
    "libpam-runtime": "pam-auth-update pam_getenv",
    "login": "nologin",
    "logsave": "logsave",
    "mount": "losetup swapoff",
    "openssh-server": "sshd",
    "passwd": "chgpasswd chpasswd cpgr cppw groupadd groupdel groupmems groupmod grpck grpconv "
               "grpunconv newusers pwck pwconv pwunconv shadowconfig useradd userdel usermod vigr vipw",
    "sysvinit-utils": "fstab-decode killall5",
    "tar": "rmt rmt-tar tarcat",
    "util-linux": "agetty blkdiscard blkzone blockdev chcpu chmem ctrlaltdel findfs fsck fsck.cramfs "
                   "fsck.minix fsfreeze fstrim getty hwclock isosize ldattach mkfs mkfs.bfs mkfs.cramfs "
                   "mkfs.minix mkswap pivot_root readprofile rtcwake runuser sulogin swaplabel switch_root "
                   "wipefs",
}
SBIN = "ifconfig sysctl modinfo blkid swapon zramctl dmidecode nginx".split()
PATHS = {name: "/usr/" + ("sbin/" if name in SBIN else "bin/") + name
         for tools in TOOLS.values() for name in tools.split()}
VERSIONS = {
    "net-tools": "2.10-1.3", "kmod": "34.2-2", "udev": "257.7-1",
    "mount": "2.41-5", "libc-bin": "2.41-12", "pciutils": "1:3.13.0-2",
    "dmidecode": "3.6-2", "lsb-release": "12.1-1", "postgresql-client-17": "17.5-1",
    "adduser": "3.152", "base-passwd": "3.6.7", "logsave": "1.47.2-3",
    "libpam-modules-bin": "1.7.0-5", "libpam-runtime": "1.7.0-5",
    "bsdutils": "1:2.41-5", "dash": "0.5.12-12", "debconf": "1.5.91",
    "debianutils": "5.23.2", "diffutils": "1:3.10-4", "e2fsprogs": "1.47.2-3",
    "findutils": "4.10.0-3", "gpgv": "2.4.7-21", "grep": "3.11-4", "gzip": "1.13-1",
    "init-system-helpers": "1.69", "login": "1:4.17.4-2", "mawk": "1.3.4.20250131-1",
    "ncurses-bin": "6.5+20250216-2", "passwd": "1:4.17.4-2", "sed": "4.9-2",
    "sensible-utils": "0.0.25", "sysvinit-utils": "3.14-4", "tar": "1.35+dfsg-3.1",
    "ucf": "3.0052", "wtmpdb": "0.73.0-3",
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
    data["sys/class/net/lo/address"] = "00:00:00:00:00:00"
    data["proc/net/unix"] = """Num       RefCount Protocol Flags    Type St Inode Path
0000000000000000: 00000002 00000000 00010000 0001 01 1123 /run/systemd/private
0000000000000000: 00000003 00000000 00000000 0001 03 1154 /run/systemd/journal/stdout
0000000000000000: 00000003 00000000 00000000 0001 03 1155"""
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
