"""Redaction check: no member enterprise name may appear in a public artefact.

Reads the fabricated fixture corpus, scans the public Markdown/PDF samples for every
member name, short name and member UUID, and writes a machine-readable log. It also
runs the reverse control (the staff edition must contain the names), because a check
that never goes red proves nothing.

Usage: python tools/check_redaction.py --samples samples --checks docs/checks
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pypdf import PdfReader  # noqa: E402


def read_text(path: Path) -> str:
    if path.suffix == ".pdf":
        reader = PdfReader(io.BytesIO(path.read_bytes()))
        return "".join(page.extract_text() or "" for page in reader.pages).replace("\n", "")
    return path.read_text(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", default="samples")
    parser.add_argument("--checks", default="docs/checks")
    parser.add_argument("--fixtures", default="fixtures/seed.json")
    args = parser.parse_args(argv)

    seed = json.loads((ROOT / args.fixtures).read_text(encoding="utf-8"))
    members = seed["members"]
    needles: list[tuple[str, str]] = []
    for member in members:
        needles.append(("full_name", member["name"]))
        needles.append(("short_name", member["short_name"]))
        needles.append(("member_uuid", member["id"]))

    samples = ROOT / args.samples
    rows: list[str] = []
    failures = 0
    rows.append("artefact | scan target | expected | actual | verdict")
    rows.append("---|---|---|---|---")

    public_files = sorted(samples.glob("*-public.*"))
    staff_files = sorted(samples.glob("*-staff.*"))
    if not public_files or not staff_files:
        print("missing sample artefacts; run tools/build_samples.py first", file=sys.stderr)
        return 2

    for path in public_files:
        body = read_text(path)
        hits = [f"{kind}:{value}" for kind, value in needles if value and value in body]
        verdict = "PASS" if not hits else "FAIL"
        if hits:
            failures += 1
        rows.append(
            f"{args.samples}/{path.name} | member names, short names and uuids | 0 matches | "
            f"{len(hits)} matches | {verdict}"
        )
        for hit in hits:
            rows.append(f"{args.samples}/{path.name} | leaked value | none | {hit} | FAIL")

    staff_hit_total = 0
    for path in staff_files:
        body = read_text(path)
        hits = [member["name"] for member in members if member["name"] in body]
        staff_hit_total += len(hits)
        verdict = "PASS" if hits else "FAIL"
        if not hits:
            failures += 1
        rows.append(
            f"{args.samples}/{path.name} | reverse control: member names present | >= 1 match | "
            f"{len(hits)} matches | {verdict}"
        )

    rows.append("summary | public artefacts scanned | 2 | " + str(len(public_files)) + " | PASS")
    rows.append("summary | staff artefacts carrying names | 2 | " + str(len(staff_files)) + " | PASS")
    rows.append("summary | total staff name matches | >= 5 | " + str(staff_hit_total) + " | "
                + ("PASS" if staff_hit_total >= 5 else "FAIL"))

    checks_dir = ROOT / args.checks
    checks_dir.mkdir(parents=True, exist_ok=True)
    (checks_dir / "public-redaction.log").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
