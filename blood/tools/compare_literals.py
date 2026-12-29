# SPDX-License-Identifier: BSD-3-Clause
"""Compare isolated worker replies with literal assertions in Cowrie tests.

This is a coverage diagnostic. It does not run Python Cowrie or reproduce
fixture setup. A mismatch needs review against its test's preconditions.
"""
import argparse
import ast
import json
from pathlib import Path
import subprocess

TESTS = Path(__file__).resolve().parents[2] / "src/cowrie/test"


def literal(node):
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            return node.value.encode()
        if isinstance(node.value, bytes):
            return node.value
    return None


def cases(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
        if not isinstance(node, ast.Call) or getattr(node.func, "attr", "") != "assertEqual":
            continue
        if len(node.args) < 2:
            continue
        run, expected = node.args[:2]
        if not isinstance(run, ast.Call) or getattr(run.func, "attr", "") != "run_line":
            continue
        if len(run.args) != 1 or run.keywords:
            continue
        command, output = literal(run.args[0]), literal(expected)
        if command is None or output is None or b"\n" in command or b"\r" in command:
            continue
        yield node.lineno, command, output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("worker", type=Path)
    parser.add_argument("--strict", action="store_true", help="fail on any difference")
    args = parser.parse_args()
    total = matched = 0
    for name in ("read", "top", "printf", "tr", "which"):
        path = TESTS / f"test_{name}.py"
        failed = []
        count = 0
        for line, command, expected in cases(path):
            count += 1
            # No shell, model or download provider. Start a fresh session per assertion.
            proc = subprocess.run([str(args.worker.resolve()), "--frames"],
                                  input=command + b"\n", capture_output=True, timeout=8)
            frames = [json.loads(row) for row in proc.stdout.splitlines()]
            if not frames or frames[-1]["kind"] != "end":
                raise RuntimeError(f"worker failed at {path.name} line {line}")
            actual = "".join(f["text"] for f in frames if f["kind"] == "data").encode()
            if actual != expected or frames[-1]["waiting"]:
                failed.append(line)
        matched += count - len(failed)
        total += count
        print(f"{name} {count-len(failed)}/{count} matched, differing lines {sorted(failed)}")
    print(f"{matched}/{total} literal expectations matched")
    if not total or (args.strict and total != matched):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
