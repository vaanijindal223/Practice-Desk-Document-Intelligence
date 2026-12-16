"""Run the repeatable evaluation suite and print a compact summary."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    print("\nEvaluation command:", " ".join([sys.executable, "-m", "pytest", "-q"]))
    print("Exit code:", result.returncode)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
