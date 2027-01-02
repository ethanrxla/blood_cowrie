# SPDX-License-Identifier: BSD-3-Clause
"""Compile the trusted Cowrie seed into immutable Blood tables before blood build."""
import argparse
import ast
import json
import pickle
import re
import stat
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT.parent / "src/cowrie/data"


class TreeReader(pickle.Unpickler):
    def find_class(self, module, name):
        raise pickle.UnpicklingError("classes are forbidden")


def quoted(text):
    def scalar(c):
        if c == "$":
            return "$$"
        if ord(c) < 32 and c not in "\n\t\r":
            return "\\u{" + format(ord(c), "x") + "}"
        return json.dumps(c, ensure_ascii=False)[1:-1]
    return '"' + ''.join(map(scalar, text)) + '"'


def table(name, entries):
    # Keep individual match expressions small even for the full directory tree.
    items = sorted(entries.items())
    pages = []
    dispatch = []
    for start in range(0, len(items), 64):
        group = items[start:start + 64]
        fn = f"{name}_{start}"
        dispatch.append(f"    if key <= {quoted(group[-1][0])} {{ return {fn}(key) }}")
        rows = [f"        {quoted(k)} => .Some({quoted(v)})," for k, v in group]
        pages.append(f"priv fn {fn}(key: str) -> Option<str> {{\n    match key {{\n" +
                     "\n".join(rows) + '\n        _ => .None,\n    }\n}\n')
    return "\n".join(pages + [f"priv fn {name}(key: str) -> Option<str> {{\n" +
                              "\n".join(dispatch) + "\n    .None\n}\n"])


def cpu_serial(text):
    """Only replace the zero placeholder in Pi overlays, never add a serial to x86."""
    return re.sub(r"(?m)^(Serial[ \t]*:[ \t]*)0{16}(?=\r?$)", r"\g<1>10000000a6c8d34e", text)


def listing_stamp(seconds, now):
    date = datetime.fromtimestamp(seconds, timezone.utc)
    suffix = date.strftime("%H:%M" if 0 <= now - seconds < 15778476 else " %Y")
    return f"{date:%b} {date.day:2} {suffix}"


def main():
    now = datetime.now(timezone.utc).timestamp()
    parser = argparse.ArgumentParser()
    parser.add_argument("--honeyfs", type=Path)
    parser.add_argument("--full", action="store_true", help="include large and site-specific fixtures locally")
    parser.add_argument("--output", type=Path, help="destination in a disposable build tree")
    args = parser.parse_args()
    if args.full and not args.output:
        parser.error("use --output in a disposable tree for full images")
    dirs, contents, links = {}, {}, {}

    metadata = {}

    def visit(path, node):
        if path != "/":
            parent, _, name = path.rpartition("/")
            parent = parent.replace("/home/phil", "/home/guest") or "/"
            if parent == "/home" and name == "phil":
                name = "guest"
            stamp = listing_stamp(node[6], now)
            metadata.setdefault(parent, []).append(
                f"{name}\t{stat.filemode(node[5])}\t{node[2]}\t{node[3]}\t{node[4]}\t{stamp}")

        if node[1] == 1:
            names = []
            for child in node[7]:
                name = child[0]
                if not name or "/" in name or "\n" in name or name in (".", ".."):
                    raise ValueError("invalid image component")
                names.append(name)
                visit(path.rstrip("/") + "/" + name, child)
            dirs[path] = names
        elif node[1] == 0 and node[8]:
            links[path] = node[8]
        elif isinstance(node[7], bytes) and path != "/etc/shadow":
            contents[path] = node[7].decode(errors="replace")

    with (DATA / "fs.pickle").open("rb") as stream:
        visit("/", TreeReader(stream).load())
    # Match the seed session identity across passwd, group and home entries.
    for group in (dirs, contents, links):
        for key in list(group):
            if key == "/home/phil" or key.startswith("/home/phil/"):
                group["/home/guest" + key[len("/home/phil"):]] = group.pop(key)
    if "phil" in dirs.get("/home", []):
        dirs["/home"].remove("phil")
        dirs["/home"].append("guest")
    for path in ("/etc/passwd", "/etc/group"):
        if path in contents:
            contents[path] = contents[path].replace("Phil California", "Guest").replace("phil", "guest")
    if args.honeyfs:
        if not args.full or not args.honeyfs.is_dir():
            parser.error("--honeyfs requires --full and a directory")
        # Hardware profiles replace the seed's sysfs tree, including links
        # that would otherwise redirect reads into the original machine.
        if any((args.honeyfs / name).exists() for name in ("proc/cpuinfo", "sys", "hardware")):
            for group in (dirs, contents, links, metadata):
                for key in list(group):
                    if key.startswith("/sys/"):
                        del group[key]
            dirs["/sys"] = []
            metadata["/sys"] = []
        # Sizes, owners and dates follow the added files. Private names lose group and world access.
        homes = {}
        accounts = args.honeyfs / "etc/passwd"
        text = accounts.read_text(errors="replace") if accounts.is_file() else contents.get("/etc/passwd", "")
        for row in text.splitlines():
            field = row.split(":")
            if len(field) == 7 and field[5].startswith("/home/"):
                homes[field[5]] = (field[2], field[3])

        def describe(path, f):
            parent, _, name = path.rpartition("/")
            rows = metadata.setdefault(parent or "/", [])
            old = next((r for r in rows if r.startswith(name + "\t")), None)
            if old and f.is_dir():
                return
            uid, gid = homes.get("/".join(path.split("/")[:3]), ("0", "0"))
            private = any(p in (".aws", ".ssh", ".bash_history") for p in path.split("/"))
            mode = stat.filemode((stat.S_IFDIR | 0o755 if f.is_dir() else stat.S_IFREG | 0o644) & ~(0o077 if private else 0))
            if old:
                mode, uid, gid = old.split("\t")[1:4]
                rows.remove(old)
            size = 4096 if f.is_dir() else f.stat().st_size
            stamp = listing_stamp(f.stat().st_mtime, now)
            rows.append(f"{name}\t{mode}\t{uid}\t{gid}\t{size}\t{stamp}")

        # A supplied home replaces the seed account's one.
        if (args.honeyfs / "home").is_dir() and "/home/guest" not in homes:
            for group in (dirs, contents, links, metadata):
                for key in [k for k in group if k == "/home/guest" or k.startswith("/home/guest/")]:
                    del group[key]
            dirs["/home"] = [n for n in dirs["/home"] if n != "guest"]
            metadata["/home"] = [r for r in metadata["/home"] if not r.startswith("guest\t")]
        for f in sorted(args.honeyfs.rglob("*")):
            if f.relative_to(args.honeyfs).parts[0] == "hardware":
                continue
            if f.is_dir() and not f.is_symlink():
                path = "/" + f.relative_to(args.honeyfs).as_posix()
                describe(path, f)
                dirs.setdefault(path, [])
                parent = path.rpartition("/")[0] or "/"
                if f.name not in dirs[parent]:
                    dirs[parent].append(f.name)
            if f.is_symlink() or not f.is_file():
                continue
            rel = f.relative_to(args.honeyfs)
            path = "/" + rel.as_posix()
            if path == "/etc/shadow" or f.stat().st_size > 32768:
                continue
            contents[path] = f.read_bytes().decode(errors="replace")
            if path == "/proc/cpuinfo":
                contents[path] = cpu_serial(contents[path])
            describe(path, f)
            parent = "/"
            for name in rel.parts:
                names = dirs.setdefault(parent, [])
                if name not in names:
                    names.append(name)
                parent = parent.rstrip("/") + "/" + name
    commands = {f.name: f.read_bytes().decode(errors="replace")
                for f in sorted((DATA / "txtcmds").rglob("*")) if f.is_file()}
    processes = json.loads((DATA / "cmdoutput.json").read_bytes())["command"]["ps"]
    def process_time(row):
        seconds = int(row.get("TIME", 0))
        return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"

    def comm(row):
        command = row["COMMAND"]
        if command.startswith("[") and command.endswith("]"):
            return command[1:-1]  # Kernel thread names may contain slashes.
        return command.split()[0].rsplit("/", 1)[-1].strip("[]")

    commands["ps -e"] = "".join(
        f"{r['PID']:7} {r.get('TTY', '?'):<8} {process_time(r)} {comm(r)}\n" for r in processes)
    commands["ps -ef"] = "".join(
        f"{r['USER']:<8} {r['PID']:7} {r.get('PPID', 0):7}  0 {r['START']:5} "
        f"{r.get('TTY', '?'):<8} {process_time(r)} {r['COMMAND']}\n" for r in processes)
    commands["ps aux"] = "".join(
        f"{r['USER']:<8} {r['PID']:7} {r.get('CPU', 0):4.1f} {r.get('MEM', 0):4.1f} "
        f"{r.get('VSZ', 0) // 1024:6} {r.get('RSS', 0) // 1024:5} {r.get('TTY', '?'):<8} "
        f"{r['STAT']:<4} {r['START']:5} {process_time(r)[3:]:>6} {r['COMMAND']}\n" for r in processes)
    def top_row(row):
        command = row["COMMAND"].strip()
        name = (command[1:-1] if command.startswith("[") and command.endswith("]")
                else command.split()[0].rsplit("/", 1)[-1].lstrip("-").rstrip(":")[:15])
        state = row.get("STAT") or "S"
        priority, nice = (0, -20) if "<" in state else (39, 19) if "N" in state else (20, 0)
        user = row["USER"]
        label = user if len(user) <= 8 else user[:7] + "+"
        virt, res = row.get("VSZ", 0) // 1024, row.get("RSS", 0) // 1024
        spent = float(row.get("TIME", 0))
        seconds = min(59, round((spent - int(spent)) * 100))

        def kib(n):
            return f"{n / 1048576:.1f}g" if n > 9999999 else str(n)

        prefix = (f"{row['PID']:7} {label:<8} {priority:3} {nice:3} {kib(virt):>7} "
                  f"{kib(res):>6} {kib(res * 3 // 4):>6} {state[0]} "
                  f"{row.get('CPU', 0):5.1f} {row.get('MEM', 0):5.1f} "
                  f"{int(spent):3}:{seconds:02}.00 ")
        return "\t".join((str(row["PID"]), user, state[0], prefix, name, command))

    if args.full:
        accounts = {f[0]: (f[2], f[3]) for f in (row.split(":") for row in contents.get("/etc/passwd", "").splitlines()) if len(f) == 7}
        for row in processes:
            uid, gid = accounts.get(row["USER"], ("0", "0"))
            commands[f"proc {row['PID']}"] = "\t".join((
                str(row.get("PPID", 0)), uid, gid, comm(row).rstrip(":"),
                row["COMMAND"].replace(" ", "\0")))
        commands["proc ids"] = "\n".join(str(row["PID"]) for row in processes)
        commands["process rows"] = "\n".join(
            f"{r['PID']}\t{r['USER']}\t{comm(r).rstrip(':')}\t{r['COMMAND']}"
            for r in sorted(processes, key=lambda r: r["PID"]))
        commands["top rows"] = "\n".join(top_row(row) for row in sorted(
            processes, key=lambda r: (-r.get("CPU", 0), r["PID"])))
    if not args.full:
        # Keep site-specific data and large generated tables out of Git.
        dirs = {k: v for k, v in dirs.items() if k in ("/", "/etc", "/proc", "/usr", "/var", "/home")}
        contents = {k: v for k, v in contents.items() if k in ("/proc/cpuinfo", "/proc/meminfo", "/etc/debian_version", "/etc/passwd", "/etc/group")}
        links = {k: v for k, v in links.items() if k in ("/bin", "/sbin", "/lib")}
        commands = {k: v for k, v in commands.items() if k in ("nproc", "make", "nano", "vim", "vi", "sync", "getconf", "pico", "emacs", "locate")}
    # Only literal output constants, never import or execute command modules.
    for source in sorted((DATA.parent / "commands").glob("*.py")):
        tree = ast.parse(source.read_text(encoding="utf8"))
        if args.full and source.stem == "netstat":
            sockets = sorted((n for n in ast.walk(tree) if isinstance(n, ast.Constant)
                              and isinstance(n.value, str) and n.value.startswith("unix  ")),
                             key=lambda n: n.lineno)
            for key, literal in zip(("listen", "all", "normal"), sockets):
                commands["netstat " + key] = literal.value
        if args.full and source.stem == "dig":
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "mock_dns":
                    for domain, address in ast.literal_eval(node.value).items():
                        commands["dig " + domain] = address
        if source.stem == "enable":
            value = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                         and node.targets[0].id == "BUILTINS")
            commands["enable names"] = ast.literal_eval(value.func.value)
        if source.stem == "sudo":
            for node in tree.body:
                if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in {"sudo_shorthelp", "sudo_longhelp"}:
                    text = ast.literal_eval(node.value.func.value.func.value)
                    commands["sudo --help" if node.targets[0].id == "sudo_longhelp" else "sudo usage"] = text.strip() + "\n"
        if source.stem == "base":
            help_class = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Command_help")
            commands["help"] = next(n.value for n in ast.walk(help_class)
                                    if isinstance(n, ast.Constant) and isinstance(n.value, str) and "GNU bash" in n.value)
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            if source.stem in {"perl", "python", "chpasswd", "service", "shutdown", "unzip"}:
                for assign in ast.walk(fn):
                    if not isinstance(assign, ast.Assign) or not isinstance(assign.targets[0], ast.Name) or assign.targets[0].id != "output":
                        continue
                    try:
                        literal = ast.literal_eval(assign.value)
                    except (ValueError, TypeError):
                        continue
                    if isinstance(literal, (list, tuple)) and all(isinstance(x, str) for x in literal):
                        text = "\n".join(literal) + "\n"
                        flag = {"version": "--version", "status_all": "--status-all"}.get(fn.name, "--help")
                        commands[source.stem + " " + flag] = text
                    elif isinstance(literal, str) and literal.startswith("UnZip 6.00"):
                        commands["unzip"] = literal
                    elif isinstance(literal, str) and literal.startswith("Usage: service"):
                        commands["service --help"] = literal + "\n"
            option = {"lspci_out": "output", "print_usage_error": "help", "help": "help", "message_help": "help", "show_help": "help",
                      "do_help": "help", "uname_help": "help", "display_help": "help",
                      "print_help_message": "help", "print_version": "version",
                      "do_version": "version", "version": "version", "show_version": "version"}.get(fn.name)
            if source.stem == "ethtool" and fn.name.startswith("do_ethtool_"):
                option = fn.name[11:]
            if source.stem in {"apt", "yum"} and fn.name in {"do_moo", "do_locked"}:
                option = fn.name[3:]
            if source.stem == "git" and fn.name in {"short_usage", "display_usage"}:
                option = "usage" if fn.name == "short_usage" else "help"
            if not option:
                continue
            # Keep only unconditional, literal writes or returns.
            parts = []
            for stmt in fn.body:
                if isinstance(stmt, ast.Return) and isinstance(stmt.value, ast.Constant):
                    parts.append(stmt.value.value)
                elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                    call = stmt.value
                    if (isinstance(call.func, ast.Attribute) and call.func.attr in ("write", "errorWrite")
                            and len(call.args) == 1 and isinstance(call.args[0], ast.Constant)):
                        parts.append(call.args[0].value)
            if parts and all(isinstance(x, str) for x in parts):
                text = "".join(parts)
                if text and not text.startswith("\\nCopyright"):
                    key = source.stem if option == "output" else f"{source.stem} --{option}"
                    commands.setdefault(key, text)
        for node in ast.walk(tree):
            if source.stem == "ssh" and isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "OUTPUT":
                commands["ssh"] = "\n".join(ast.literal_eval(node.value)) + "\n"
            if not isinstance(node, ast.Assign) or not isinstance(node.targets[0], ast.Name):
                continue
            if not isinstance(node.value, ast.Constant) or not isinstance(node.value.value, str):
                continue
            name = node.targets[0].id
            if source.stem == "kill" and name in {"BASH_USAGE", "KILL_TABLE"}:
                commands["kill usage" if name == "BASH_USAGE" else "kill table"] = node.value.value
            if name == "USAGE" and source.stem in {"at", "ps", "sed", "top", "read"}:
                commands[source.stem + " --help"] = node.value.value
            if name in {"TRY_HELP", "FINGER_HELP", "APP_VERSION"}:
                continue
            option = name.split("_")[-1]
            if option not in {"HELP", "VERSION"}:
                continue
            cmd = name.rpartition("_")[0].lower() or source.stem
            text = node.value.value
            if cmd == "basename" and option == "VERSION":
                commands["dirname --version"] = text.format(name="dirname", authors="David MacKenzie and Jim Meyering")
                text = text.format(name="basename", authors="David MacKenzie")
            commands[f"{cmd} --{option.lower()}"] = text
    # A hardware profile owns the entire device inventory. Never fill holes
    # in it with captured output from the seed desktop.
    if args.honeyfs and any((args.honeyfs / name).exists() for name in ("proc/cpuinfo", "sys", "hardware")):
        for name in ("lspci", "lsusb", "lshw", "dmidecode", "dmesg"):
            commands.pop(name, None)
            source = args.honeyfs / "hardware" / name
            if not source.parent.is_symlink() and not source.is_symlink() and source.is_file():
                commands[name] = source.read_text()
    out = "// SPDX-License-Identifier: BSD-3-Clause\n// Generated by tools/image.py\nnamespace cowrie\n\n"
    for name, data in (("image_dir", {k: "\n".join(sorted(v)) for k, v in dirs.items()}),
                       ("image_content", contents), ("image_link", links), ("image_command", commands)):
        out += table(name, data) + "\n"
    out += table("image_metadata", {k: "\n".join(v) for k, v in metadata.items()
                                   if args.full or k in {"/", "/home", "/home/guest"}}) + "\n"
    target = args.output or ROOT / "src/commands/image.blood"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(out.encode())
    print(len(dirs), "directories,", len(contents), "text files,", len(links), "links,", len(commands), "responses")


if __name__ == "__main__":
    main()
