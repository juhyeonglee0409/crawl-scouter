"""v0.5 module split smoke checks."""

import importlib
import importlib.util
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


passed = failed = 0


def check(label, condition, detail=""):
    global passed, failed
    if condition:
        print(f"PASS  {label}")
        passed += 1
    else:
        suffix = f" - {detail}" if detail else ""
        print(f"FAIL  {label}{suffix}")
        failed += 1


print("\n=== 모듈 분리 import smoke ===")
modules = [
    "schemas",
    "fetcher",
    "robots",
    "detection",
    "rendering",
    "api_candidates",
    "playwright_phase2",
    "protocol_builder",
    "report_text",
    "report_html",
    "scouter",
]
loaded = []
for name in modules:
    loaded.append(importlib.import_module(name))

check("책임 모듈 import 성공", len(loaded) == len(modules))
check("scouter 엔트리포인트 import 성공", hasattr(loaded[-1], "scout"))
check("preflight legacy module removed", importlib.util.find_spec("preflight") is None)
try:
    from schemas import PreflightReport  # noqa: F401

    old_alias_removed = False
except ImportError:
    old_alias_removed = True
check("PreflightReport legacy alias removed", old_alias_removed)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
