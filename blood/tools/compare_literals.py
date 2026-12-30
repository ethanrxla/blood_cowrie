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


def prefixes(path):
    """Recover literal setup from a test method without executing Python code."""
    by_line = {}
    tree = ast.parse(path.read_text(encoding="utf8"))
    for method in ast.walk(tree):
        if not isinstance(method, ast.FunctionDef) or not method.name.startswith("test_"):
            continue
        previous = []
        for stmt in method.body:
            by_line[stmt.lineno] = tuple(previous)
            if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
                continue
            call = stmt.value
            if getattr(call.func, "attr", "") == "assertEqual" and call.args:
                call = call.args[0]
            if not isinstance(call, ast.Call) or len(call.args) != 1:
                continue
            if getattr(call.func, "attr", "") not in ("run_line", "lineReceived"):
                continue
            cmd = literal(call.args[0])
            if cmd is not None and b"\n" not in cmd and b"\r" not in cmd:
                previous.append(cmd)
    return by_line


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("worker", type=Path)
    parser.add_argument("--strict", action="store_true", help="fail on any difference")
    parser.add_argument("--replay", action="store_true",
                        help="replay literal setup and compare the last reply, including prompts")
    args = parser.parse_args()
    total = matched = 0
    for name in ("read", "top", "printf", "tr", "which"):
        path = TESTS / f"test_{name}.py"
        failed = []
        count = 0
        setup = prefixes(path) if args.replay else {}
        for line, command, expected in cases(path):
            count += 1
            # No shell, model or download provider. Start a fresh session per assertion.
            previous = setup.get(line, ())
            payload = b"\n".join((*previous, command)) + b"\n"
            proc = subprocess.run([str(args.worker.resolve()), "--frames"],
                                  input=payload, capture_output=True, timeout=8)
            frames = [json.loads(row) for row in proc.stdout.splitlines()]
            if not frames or frames[-1]["kind"] != "end":
                raise RuntimeError(f"worker failed at {path.name} line {line}")
            ends = [i for i, f in enumerate(frames) if f["kind"] == "end"]
            if len(ends) != len(previous) + 1:
                failed.append(line)
                continue
            if previous:
                frames = frames[ends[-2]+1:]
            actual = "".join(f["text"] for f in frames if f["kind"] == "data").encode()
            if actual != expected or (frames[-1]["waiting"] and not args.replay):
                failed.append(line)
        matched += count - len(failed)
        total += count
        print(f"{name} {count-len(failed)}/{count} matched, differing lines {sorted(failed)}")
    print(f"{matched}/{total} literal expectations matched")
    if not total or (args.strict and total != matched):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
