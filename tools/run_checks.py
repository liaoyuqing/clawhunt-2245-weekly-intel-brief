"""Run the whole verification battery and write the logs used as delivery evidence.

Every step is a real command executed in a subprocess; the log files under
docs/checks/ are the raw stdout of those commands (nothing is retyped by hand).

Usage:
    python tools/run_checks.py --samples samples --checks docs/checks
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


STEPS: tuple[tuple[str, list[str]], ...] = (
    ("pytest.log", [sys.executable, "-m", "pytest", "tests", "-v", "--no-header", "-p", "no:cacheprovider"]),
    ("samples.log", [sys.executable, "tools/build_samples.py", "--samples", "samples", "--checks", "docs/checks"]),
    ("redaction.log", [sys.executable, "tools/check_redaction.py", "--samples", "samples", "--checks", "docs/checks"]),
    ("hygiene.log", [sys.executable, "tools/check_hygiene.py", "--root", "."]),
)


def run_step(name: str, argv: list[str], checks_dir: Path) -> tuple[int, bool]:
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    completed = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", env=env)
    # The interpreter path is machine-specific, so the log records a stable command line.
    shown = ["python", *argv[1:]] if argv and argv[0] == sys.executable else list(argv)
    body = (
        f"$ {' '.join(shown)}\n"
        f"$ started_at_utc {started}\n"
        f"$ cwd {ROOT.name}\n"
        "---- stdout ----\n"
        f"{completed.stdout}\n"
        "---- stderr ----\n"
        f"{completed.stderr}\n"
        f"---- EXIT {completed.returncode} ----\n"
    )
    (checks_dir / name).write_text(body, encoding="utf-8")
    ok = completed.returncode == 0
    print(f"{name}: EXIT {completed.returncode}")
    return completed.returncode, ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checks", default="docs/checks")
    parser.add_argument("--samples", default="samples")
    args = parser.parse_args(argv)
    checks_dir = ROOT / args.checks
    checks_dir.mkdir(parents=True, exist_ok=True)

    failures = 0
    for name, command in STEPS:
        step_argv = [arg.replace("samples", args.samples) for arg in command]
        code, ok = run_step(name, step_argv, checks_dir)
        failures += 0 if ok else 1
    summary = "\n".join(
        f"{name}: {'passed' if (checks_dir / name).read_text(encoding='utf-8').rstrip().endswith('EXIT 0 ----') else 'failed'}"
        for name, _ in STEPS
    )
    (checks_dir / "summary.log").write_text(summary + "\n", encoding="utf-8")
    print(summary)
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
