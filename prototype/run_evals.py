#!/usr/bin/env python3
"""Run the full synthetic evaluation pack and write a machine-readable summary."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prototype.tests.test_competing import run_pack


def run_unittest_suite() -> dict:
    loader = unittest.TestLoader()
    start = str(Path(__file__).resolve().parent / "tests")
    suite = loader.discover(start, pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return {
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "ok": result.wasSuccessful(),
        "failure_names": [str(t) for t, _ in result.failures],
        "error_names": [str(t) for t, _ in result.errors],
    }


def main() -> int:
    unit = run_unittest_suite()
    competing = {"A": run_pack("A"), "B": run_pack("B")}
    payload = {
        "epistemic": "MEASUREMENT of synthetic fixtures only; not SATRAP; not live Hermes.",
        "upstream_ref": "NousResearch/hermes-agent@01a1037d1e6d7b6eb96a786ef282c3aea4818194",
        "unit": unit,
        "competing": competing,
    }
    out = Path(__file__).resolve().parent / "last_eval.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if unit["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
