# SPDX-License-Identifier: BSD-3-Clause
"""Run from blood/ with python3 tests/check_serial.py."""
from pathlib import Path
import runpy

serial = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/image.py"))["cpu_serial"]
fixture = "Hardware\t: BCM2711\nSerial\t\t: 0000000000000000\n"
result = serial(fixture)
assert result != fixture and len(result) == len(fixture)
assert result == serial(fixture) == serial(result)
assert serial("processor\t: 0\n") == "processor\t: 0\n"
assert serial("Serial : 10000000abcd1234\n") == "Serial : 10000000abcd1234\n"
