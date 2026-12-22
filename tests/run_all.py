"""One-command regression gate: unit contracts -> desktop flow -> web flow."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STEPS = [
    ("unit", [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"]),
    ("desktop", [sys.executable, "-B", "tests/desktop_flow.py"]),
    ("web", [sys.executable, "-B", "tests/web_flow.py"]),
]


def main() -> int:
    for name, cmd in STEPS:
        print(f"=== {name} ===", flush=True)
        code = subprocess.call(cmd, cwd=ROOT)
        if code:
            print(f"FAILED: {name} (exit {code})")
            return code
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
