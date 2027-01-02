# SPDX-License-Identifier: BSD-3-Clause
"""Run against a full worker built with --honeyfs pointing at the generated fixture."""
import sys
from pathlib import Path
from cmpshell import worker

if sys.argv[1] == "--fixture":
    for path, data in {"hardware/lspci": "00:02.0 VGA compatible controller: Fixture",
                       "sys/class/dmi/id/product_name": "Fixture-DMI",
                       "sys/bus/pci/devices/0000:00:02.0/vendor": "0x1234"}.items():
        file = Path(sys.argv[2]) / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(data + "\n")
    sys.exit()

def run(line):
    return worker(sys.argv[1], "exec", line)[0].strip()

if sys.argv[2] == "hardware":
    dmi = run("cat /sys/class/dmi/id/product_name")
    pci = run("ls -1 /sys/bus/pci/devices").split()
    assert (dmi, pci) == ("Fixture-DMI", ["0000:00:02.0"]), (dmi, pci)
    assert run("cat /sys/bus/pci/devices/0000:00:02.0/vendor") == "0x1234"
    assert run("lspci").startswith("00:02.0 VGA")
else:
    for prefix in ("", "true; id >/dev/null; echo skip >/dev/null; "):
        lines = run("echo $$; " + prefix + """sh -c 'echo $$ $PPID; ps -ef; cat /proc/$$/status; cat /proc/$PPID/comm'; echo $$""").splitlines()
        child, parent = lines[1].split()
        assert lines[0] == parent == lines[-1], lines[:2]
        assert any(row.split()[1:3] == [child, parent] for row in lines if len(row.split()) > 2)
        assert any(row.split() == ["PPid:", parent] for row in lines)
        assert lines[-2] == "bash", lines[-3:]
print(sys.argv[2], "passed")
