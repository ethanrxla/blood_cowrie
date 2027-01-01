"""Hardware and household service overrides for the shared Debian image."""
import base64
import gzip

CPU = "Intel(R) Celeron(R) CPU J3455 @ 1.50GHz"
MODEL = "NUC6CAYH"
VENDOR = "Intel Corporation"
SERIAL = "G6AY00000042"
PCI = [
    ("00:00.0", "0600", "8086", "5af0", "Host bridge: Intel Corporation Apollo Lake", ""),
    ("00:02.0", "0300", "8086", "5a85", "VGA compatible controller: Intel Corporation HD Graphics 500", "i915"),
    ("00:12.0", "0106", "8086", "5ae3", "SATA controller: Intel Corporation Apollo Lake SATA AHCI Controller", "ahci"),
    ("00:15.0", "0c03", "8086", "5aa8", "USB controller: Intel Corporation Apollo Lake USB xHCI", "xhci_hcd"),
    ("00:1c.0", "0200", "10ec", "8168", "Ethernet controller: Realtek RTL8111/8168 Gigabit Ethernet", "r8169"),
]
MODULES = ("i915", "ahci", "r8169", "xhci_pci")


def configure(inventory, packages):
    inventory.PCI = PCI
    packages.pop("cloud-init")
    for name in inventory.TOOLS.pop("cloud-init").split():
        del inventory.PATHS[name]


def files(data, boot, host, site):
    # Reuse the Debian accounts, web service, histories and archive fixtures.
    for path in list(data):
        value = data.pop(path)
        if "cloud" in path or "/.aws/" in path or "vda" in path:
            continue
        path = path.replace("orders", "recipes")
        data[path] = (value.replace("orders", "recipes").replace("web-01", host)
                      .replace("198.51.100.41", "10.0.0.37").replace("vda", "sda")
                      .replace("192.0.2.1", "10.0.0.1").replace("010200C0", "0100000A")
                      .replace("000200C0", "0000000A"))
    for path in (site / "bait").rglob("*"):
        if path.is_file() and not path.is_symlink() and not path.name.startswith(".env"):
            data[path.relative_to(site / "bait").as_posix()] = path.read_text()
    data.update({
        "var/backups/recipes.sql.gz": "@DAY@",
        "etc/machine-id": "b235f2de9e744e37ac6adc1f7af4b122",
        "etc/network/interfaces.d/lan": "auto eth0\niface eth0 inet dhcp",
        "proc/cmdline": "root=/dev/sda1 ro quiet net.ifnames=0",
        "proc/partitions": "major minor  #blocks  name\n\n   8  0  234431064 sda\n   8  1  234430040 sda1",
        "sys/block/sda/size": "468862128", "sys/class/block/sda/size": "468862128",
        "sys/class/block/sda1/size": "468860080", "sys/block/sda/queue/rotational": "0",
        "sys/block/sda/device/model": "SATA SSD 240GB", "dev/sda": "", "dev/sda1": "",
        "proc/modules": "\n".join(f"{name} {size} 1 - Live 0x0000000000000000"
                                  for name, size in zip(MODULES, (4325376, 49152, 122880, 24576))),
        "proc/meminfo": """MemTotal:        8060928 kB
MemFree:         2097152 kB
MemAvailable:    6356992 kB
Buffers:          131072 kB
Cached:          4128768 kB
SReclaimable:      65536 kB
Shmem:             32768 kB
SwapTotal:             0 kB
SwapFree:              0 kB""",
    })
    for prefix in ("sys/class/dmi/id", "sys/devices/virtual/dmi/id"):
        for key, value in {"sys_vendor": VENDOR, "board_vendor": VENDOR, "product_name": MODEL,
                           "bios_vendor": "Intel Corp.", "product_serial": SERIAL}.items():
            data[f"{prefix}/{key}"] = value
    for field in ("online", "possible", "present"):
        data["sys/devices/system/cpu/" + field] = "0-3"
    for i in range(4):
        data[f"sys/devices/system/cpu/cpu{i}/topology/core_id"] = str(i)
    data["proc/cpuinfo"] = "\n\n".join(f"""processor	: {i}
vendor_id	: GenuineIntel
cpu family	: 6
model		: 92
model name	: {CPU}
stepping	: 9
cpu MHz		: 1500.000
cache size	: 1024 KB
physical id	: 0
siblings	: 4
core id		: {i}
cpu cores	: 4
flags		: fpu vme de pse tsc msr pae mce cx8 apic sep mtrr pge cmov pat mmx fxsr sse sse2 ht syscall nx lm constant_tsc ssse3 sse4_1 sse4_2 aes vmx
bogomips	: 2995.20""" for i in range(4))


def prepare(dirs, metadata, links, contents, commands):
    # The image is text only. Store the archive separately for binary pipelines.
    path = "/var/backups/recipes.sql.gz"
    sql = b"-- PostgreSQL database dump\nCREATE TABLE public.recipes (id integer, title text);\n"
    raw = gzip.compress(sql, mtime=0)
    commands["gzip "+path] = base64.b64encode(raw).decode()
    contents[path] = commands["gzip "+path]
    for i, row in enumerate(metadata["/var/backups"]):
        fields = row.split("\t")
        if fields[0] == "recipes.sql.gz":
            fields[4] = str(len(raw))
            metadata["/var/backups"][i] = "\t".join(fields)


    # Decode only the build-time escape used for PCI addresses.
    for group in (dirs, metadata, links, contents):
        for key in list(group):
            value = group.pop(key)
            if isinstance(value, list):
                value = [row.replace("@colon@", ":") for row in value]
            group[key.replace("@colon@", ":")] = value


def answers(table, host, kernel):
    disk = """Filesystem      1K-blocks    Used Available Use% Mounted on
udev              3997696       0   3997696   0% /dev
tmpfs              806092     852    805240   1% /run
/dev/sda1       230000000 6324224 212175776   3% /
tmpfs             4030464       0   4030464   0% /dev/shm"""
    human = """Filesystem      Size  Used Avail Use% Mounted on
udev            3.9G     0  3.9G   0% /dev
tmpfs           788M  852K  787M   1% /run
/dev/sda1       220G  6.1G  203G   3% /
tmpfs           3.9G     0  3.9G   0% /dev/shm"""
    for key in list(table):
        if key.split()[0] == "df":
            text = disk if key in ("df", "df -k") else human
            table[key] = text + "\n"
            continue
        if key.startswith(("cloud-", "systemd-detect-virt")):
            del table[key]
            continue
        table[key] = (table[key].replace("vda", "sda").replace("252:", "8:")
                      .replace("30G", "224G")
                      .replace("22G", "203G").replace("22%", "3%")
                      .replace("192.0.2.20", "@LAN@").replace("192.0.2.", "10.0.0.")
                      .replace("archive-orders", "archive-recipes"))
    table["hostnamectl"] = table["hostnamectl status"] = f""" Static hostname: {host}
       Icon name: computer-desktop
         Chassis: desktop
      Machine ID: b235f2de9e744e37ac6adc1f7af4b122
Operating System: Debian GNU/Linux 13 (trixie)
          Kernel: Linux {kernel}
    Architecture: x86-64
 Hardware Vendor: {VENDOR}
  Hardware Model: {MODEL}
"""
    table["lscpu"] = f"""Architecture:                         x86_64
CPU op-mode(s):                       32-bit, 64-bit
Byte Order:                           Little Endian
CPU(s):                               4
On-line CPU(s) list:                  0-3
Vendor ID:                            GenuineIntel
Model name:                           {CPU}
Thread(s) per core:                   1
Core(s) per socket:                   4
Socket(s):                            1
Virtualization:                       VT-x
"""
    for key in ("getconf _NPROCESSORS_ONLN", "getconf _NPROCESSORS_CONF"):
        table[key] = "4\n"
    table["dmidecode -s system-manufacturer"] = VENDOR + "\n"
    table["dmidecode -s system-product-name"] = MODEL + "\n"
    for key in ("dmidecode", "dmidecode -t system", "dmidecode -t 1"):
        table[key] = f"System Information\n Manufacturer: {VENDOR}\n Product Name: {MODEL}\n Serial Number: {SERIAL}\n"
    table["free -h"] = table["free --human"] = """               total        used        free      shared  buff/cache   available
Mem:           7.7Gi       1.6Gi       2.0Gi        32Mi       4.1Gi       6.1Gi
Swap:             0B          0B          0B
"""
    table["dmesg"] = f"""[    0.000000] Linux version {kernel}
[    0.000000] DMI: {VENDOR} {MODEL}
[    0.312000] smp: Brought up 1 node, 4 CPUs
[    0.432104] sd 0:0:0:0: [sda] 468862128 512-byte logical blocks (240 GB/224 GiB)
[    0.441321]  sda: sda1
[    1.301102] r8169 0000:00:1c.0 eth0: RTL8168
"""


def integrate(root, replace, site):
    src = root / "src"
    profile = src / "profile.blood"
    replace(profile, "priv fn site_prompt(s: Session) -> Option<str> { .None }",
            (site / "prompt.blood.in").read_text() + (site / "network.blood.in").read_text())
    replace(src / "main.blood", "s.local_text = policy.local_address.clone()",
            "s.local_text = home_address(policy.local_address)")
    replace(src / "shell.blood", 'local_text: str = "192.0.2.20"', 'local_text: str = "10.0.0.42"')
    replace(src / "commands/network.blood", "192.0.2.53#53(192.0.2.53)", "10.0.0.1#53(10.0.0.1)")
    displays = src / "commands/displays.blood"
    for last in ("0", "1"):
        replace(displays, "192.0.2." + last + " ", "10.0.0." + last + " ")
    replace(profile, '    if cmd == "crontab" &&', r'''    if cmd == "systemd-detect-virt" && (n == 1 || arg == "--vm" || arg == "--container" || arg == "-q" || arg == "--quiet") {
        let quiet = w.contains("-q") || w.contains("--quiet")
        return .Some(Reply { text: if quiet { "" } else { "none\n" }, status: 1 })
    }
    if cmd == "crontab" &&''')
    for key in ('"cloud $key"', '"cloud ip route"', '"cloud ip addr"',
                'if last == "eth0" { "cloud ip addr show eth0" } else { "cloud ip addr" }'):
        replace(profile, f"image_command({key})", f"home_command(s, {key})")
    replace(profile, 'if image_command(cmd) is .Some(text)', 'if home_command(s, cmd) is .Some(text)')
    replace(profile, 'for line in (image_command(cmd) ?? "").lines() {\n            if !line.starts_with',
            'for line in (home_command(s, cmd) ?? "").lines() {\n            if !line.starts_with')
    replace(profile, "_NPROCESSORS_ONLN 1", "_NPROCESSORS_ONLN 4")
    replace(profile, "/dev/vda1", "/dev/sda1")
    replace(profile, 'last == "virtio_net" || last == "virtio_blk"', " || ".join(f'last == "{m}"' for m in MODULES))
    replace(profile, '    text.push("   4: 140200C0:', '''    let local = ""
    for octet in s.local_text.split(".") {
        let part = std.text.fmt_hex_u64_upper(std.num.parse_u64(octet) ?? 0, 2)
        local = "$part$local"
    }
    text.push("   4: $local:''')
    host = src / "commands/host.blood"
    replace(host, 'let text = "cpu  $cpu\\ncpu0 $cpu\\n"', r'''let total = idle * 4
        let text = "cpu  367684 0 152412 ${total}00 3680 0 2224 0 0 0\ncpu0 $cpu\ncpu1 $cpu\ncpu2 $cpu\ncpu3 $cpu\n"''')
    replace(host, '$seconds.00 $idle.00', '$seconds.00 ${idle*4}.00')
