"""Blocking pip-audit gate: fails CI on any vulnerability with a published fix version (SEC-PROD-1)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, List, Optional, Set, Tuple


def evaluate_pip_audit_report(
    report: dict[str, Any],
    ignored_ids: Optional[Set[str]] = None,
) -> Tuple[List[str], List[str]]:
    """Classify pip-audit JSON findings into ``(fixable_failures, unfixed_advisories)``."""
    ignored = {i.strip().upper() for i in (ignored_ids or set()) if i.strip()}
    fixable_failures: List[str] = []
    unfixed_advisories: List[str] = []

    for dep in report.get("dependencies") or []:
        pkg_name = str(dep.get("name") or "unknown")
        pkg_ver = str(dep.get("version") or "unknown")
        for vuln in dep.get("vulns") or []:
            vuln_id = str(vuln.get("id") or "UNKNOWN")
            if vuln_id.upper() in ignored:
                continue
            fix_versions = [str(v) for v in (vuln.get("fix_versions") or []) if str(v).strip()]
            if fix_versions:
                fixable_failures.append(
                    f"{pkg_name}=={pkg_ver}: {vuln_id} (fix available: {', '.join(fix_versions)})"
                )
            else:
                unfixed_advisories.append(
                    f"{pkg_name}=={pkg_ver}: {vuln_id} (no upstream fix published)"
                )

    return fixable_failures, unfixed_advisories


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Enforce blocking pip-audit check on fixable CVEs.")
    parser.add_argument("--requirements", default="requirements.txt", help="Path to requirements.txt")
    parser.add_argument("--input-json", default="", help="Optional pre-generated pip-audit JSON file")
    parser.add_argument("--ignore", action="append", default=[], help="Vulnerability ID to ignore (explicit)")
    args = parser.parse_args(argv)

    if args.input_json:
        report_text = Path(args.input_json).read_text(encoding="utf-8")
        report = json.loads(report_text)
    else:
        proc = subprocess.run(
            [sys.executable, "-m", "pip_audit", "-r", args.requirements, "--format=json"],
            capture_output=True,
            text=True,
            check=False,
        )
        stdout = (proc.stdout or "").strip()
        if not stdout:
            print(f"[ERROR] pip-audit produced no JSON output (exit {proc.returncode}): {proc.stderr}", file=sys.stderr)
            return proc.returncode or 1
        report = json.loads(stdout)

    failures, unfixed = evaluate_pip_audit_report(report, set(args.ignore))
    for item in unfixed:
        print(f"[ADVISORY - NO FIX] {item}")
    if failures:
        print("[FAIL] Fixable Python dependency vulnerabilities detected:", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1

    print(f"[OK] pip-audit gate passed (0 fixable vulnerabilities; {len(unfixed)} unfixed advisories logged).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
