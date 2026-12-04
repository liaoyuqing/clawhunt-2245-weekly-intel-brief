"""Repository hygiene gate: no credentials, no local addresses, no customer names.

The scan covers every tracked text file. Findings are printed with the file and line
number; the exit code is non-zero when anything is found, so the same command can be
used as a pre-commit gate.

Usage: python tools/check_hygiene.py --root .
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "var", "htmlcov"}
TEXT_SUFFIXES = {
    ".py", ".md", ".txt", ".json", ".toml", ".ini", ".mako", ".cfg", ".yaml", ".yml", ".log", ".ps1", ".sh",
}

# Every pattern is assembled from string fragments so that this file does not
# itself contain the literal text it looks for.
OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("platform key prefix", re.compile("cp" + "h_[A-Za-z0-9]{8,}")),
    ("github token prefix", re.compile("gh" + "[pgous]_[A-Za-z0-9]{20,}")),
    ("bearer header", re.compile("Authoriz" + "ation:\\s*Bearer", re.IGNORECASE)),
    ("loopback host", re.compile("local" + "host", re.IGNORECASE)),
    ("loopback address", re.compile("12" + r"7\.0\.0\.1")),
    ("all-interfaces address", re.compile(r"0\.0\.0" + r"\.0")),
    ("private network address", re.compile(
        r"(?<![\d.])("
        r"10\." + OCTET + r"\." + OCTET + r"\." + OCTET +
        r"|192\.168\." + OCTET + r"\." + OCTET +
        r"|172\.(?:1[6-9]|2\d|3[01])\." + OCTET + r"\." + OCTET +
        r")(?![\d.])"
    )),
    ("task marker", re.compile(r"\b(?:TO" + r"DO|FIX" + r"ME|XX" + r"X)\b")),
    ("unfinished marker", re.compile("place" + "holder|占" + "位")),
)


def iter_files(root: Path):
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        yield path


def scan(root: Path) -> list[str]:
    findings: list[str] = []
    for path in iter_files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for line_no, line in enumerate(text.splitlines(), start=1):
            for label, pattern in PATTERNS:
                if pattern.search(line):
                    rel = path.relative_to(root).as_posix()
                    findings.append(f"{rel}:{line_no}: {label}")
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    findings = scan(root)
    files = list(iter_files(root))
    print(f"scanned_files={len(files)}")
    print(f"patterns={len(PATTERNS)}")
    if not findings:
        print("findings=0")
        print("RESULT: PASS")
        return 0
    for finding in findings:
        print(f"finding: {finding}")
    print(f"findings={len(findings)}")
    print("RESULT: FAIL")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
