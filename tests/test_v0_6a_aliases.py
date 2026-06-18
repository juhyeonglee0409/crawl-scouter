"""v0.6 terminology cleanup.

Canonical names must work. Removed legacy aliases must fail.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from detection import (
    ACCESS_CONTROL_SIGNATURES,
    GATE_BODY_SIGNATURES,
    GATE_STATUS_CODES,
    detect_access_control_provider,
    detect_gate,
)
from schemas import (
    DEFAULT_UA,
    STRONG,
    BestPath,
    Evidence,
    GateSignal,
    GateStatus,
    HttpProbe,
    RenderMode,
)

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        suffix = f" - {detail}" if detail else ""
        print(f"FAIL  {name}{suffix}")


def expect_import_error(name, stmt):
    try:
        exec(stmt, {})
    except ImportError:
        check(name, True)
    else:
        check(name, False, "ImportError not raised")


def make_http(status, headers=None, title=None):
    return HttpProbe(
        final_url="https://example.com/",
        status_code=status,
        redirect_chain=["https://example.com/"],
        content_type="text/html",
        encoding="utf-8",
        content_length=100,
        response_headers=headers or {},
        title=title,
        meta_description=None,
        elapsed_ms=10,
    )


print("\n=== 1) canonical names ===")
check("DEFAULT_UA는 CharlesSmith/0.10.1", DEFAULT_UA == "CharlesSmith/0.10.1", DEFAULT_UA)

gate = GateSignal(
    access_restricted=True,
    reason="HTTP 429",
    evidence=[Evidence("차단 status HTTP 429", STRONG, "required")],
)
check("GateSignal import 성공", isinstance(gate, GateSignal))
check("GateSignal.access_restricted 동작", gate.access_restricted is True)
check("GateStatus import/값", GateStatus.RESTRICTED.value == "restricted")
check("BestPath import/값", BestPath.MANUAL_REVIEW.value == "manual_review")
check("RenderMode.VERIFICATION_GATE 접근 가능", RenderMode.VERIFICATION_GATE.value == "verification_gate")
check("verification_gate 문자열 enum 수용", RenderMode("verification_gate") is RenderMode.VERIFICATION_GATE)
check("GATE_STATUS_CODES 접근 가능", GATE_STATUS_CODES == {403, 429})
check("GATE_BODY_SIGNATURES 접근 가능", "security checkpoint" in GATE_BODY_SIGNATURES)
check("ACCESS_CONTROL_SIGNATURES 접근 가능", bool(ACCESS_CONTROL_SIGNATURES))

html = "<html><title>Just a moment...</title><body>checking your browser</body></html>"
http = make_http(403, {"cf-mitigated": "challenge"}, "Just a moment...")
signal = detect_gate(http, html, http.title)
provider = detect_access_control_provider(http.response_headers, html)
check("detect_gate는 GateSignal 반환", isinstance(signal, GateSignal))
check("detect_gate access_restricted True", signal.access_restricted is True)
check("detect_access_control_provider 결과", provider[0] == "Cloudflare")


print("\n=== 2) legacy aliases removed ===")
expect_import_error("BlockSignal import fails", "from schemas import BlockSignal")
expect_import_error("PreflightReport import fails", "from schemas import PreflightReport")
expect_import_error("detect_block import fails", "from detection import detect_block")
expect_import_error("detect_antibot_provider import fails", "from detection import detect_antibot_provider")
expect_import_error("CHALLENGE_STATUS_CODES import fails", "from detection import CHALLENGE_STATUS_CODES")
expect_import_error("CHALLENGE_BODY_SIGNATURES import fails", "from detection import CHALLENGE_BODY_SIGNATURES")
expect_import_error("PROVIDER_SIGNATURES import fails", "from detection import PROVIDER_SIGNATURES")

try:
    RenderMode.BLOCKED_CHALLENGE
except AttributeError:
    check("RenderMode.BLOCKED_CHALLENGE AttributeError", True)
else:
    check("RenderMode.BLOCKED_CHALLENGE AttributeError", False)

try:
    RenderMode("blocked_challenge")
except ValueError:
    check("blocked_challenge enum value rejected", True)
else:
    check("blocked_challenge enum value rejected", False)

try:
    signal.is_blocked
except AttributeError:
    check("GateSignal.is_blocked AttributeError", True)
else:
    check("GateSignal.is_blocked AttributeError", False)

try:
    GateSignal(is_blocked=True)
except TypeError:
    check("GateSignal(is_blocked=...) TypeError", True)
else:
    check("GateSignal(is_blocked=...) TypeError", False)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
