"""v0.8 release input validation tests."""

import argparse
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scouter import _parse_delay_arg, _validate_scout_inputs, scout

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


def raises_value_error(fn, expected_text):
    try:
        fn()
    except ValueError as exc:
        return expected_text in str(exc), str(exc)
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"
    return False, "no exception"


print("\n=== scout() 입력 검증 ===")
url, parsed, delay = _validate_scout_inputs(" https://example.com/path?q=1 ", "TestUA/1.0", None)
check("URL 앞뒤 공백 제거", url == "https://example.com/path?q=1")
check("http/https URL 파싱", parsed.scheme == "https" and parsed.netloc == "example.com")
check("delay None 유지", delay is None)

ok, detail = raises_value_error(lambda: scout(123, "abc"), "유효하지 않은 URL")
check("숫자 URL은 ValueError", ok, detail)

ok, detail = raises_value_error(lambda: scout(""), "유효하지 않은 URL")
check("빈 URL은 ValueError", ok, detail)

ok, detail = raises_value_error(lambda: scout("example.com"), "유효하지 않은 URL")
check("스킴 없는 URL은 ValueError", ok, detail)

ok, detail = raises_value_error(lambda: scout("ftp://example.com"), "유효하지 않은 URL")
check("http/https 외 스킴은 ValueError", ok, detail)

ok, detail = raises_value_error(lambda: scout("https://example.com", ""), "User-Agent")
check("빈 UA는 ValueError", ok, detail)

ok, detail = raises_value_error(lambda: scout("https://example.com", "TestUA/1.0", "abc"), "delay")
check("문자열 delay는 ValueError", ok, detail)

ok, detail = raises_value_error(lambda: scout("https://example.com", "TestUA/1.0", True), "delay")
check("bool delay는 ValueError", ok, detail)

ok, detail = raises_value_error(lambda: scout("https://example.com", "TestUA/1.0", -1), "delay")
check("음수 delay는 ValueError", ok, detail)

ok, detail = raises_value_error(lambda: scout("https://example.com", "TestUA/1.0", math.nan), "delay")
check("NaN delay는 ValueError", ok, detail)

_, _, normalized_delay = _validate_scout_inputs("https://example.com", "TestUA/1.0", 2)
check("정수 delay는 float로 정규화", normalized_delay == 2.0)

print("\n=== CLI delay 검증 ===")
check("delay parser 정상값", _parse_delay_arg("1.5") == 1.5)
try:
    _parse_delay_arg("abc")
except argparse.ArgumentTypeError as exc:
    check("delay parser 문자열 거부", "delay" in str(exc), str(exc))
else:
    check("delay parser 문자열 거부", False, "no exception")

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
scouter_path = os.path.join(root, "scouter.py")

bad_delay = subprocess.run(
    [sys.executable, scouter_path, "https://example.com", "--delay", "abc"],
    capture_output=True,
    text=True,
    encoding="utf-8",
)
check(
    "CLI 문자열 delay → 한 줄 에러",
    bad_delay.returncode == 2
    and "delay는 0 이상의 숫자여야 합니다" in bad_delay.stderr
    and "Traceback" not in bad_delay.stderr
    and "usage:" not in bad_delay.stderr,
    bad_delay.stderr,
)

negative_delay = subprocess.run(
    [sys.executable, scouter_path, "https://example.com", "--delay", "-1"],
    capture_output=True,
    text=True,
    encoding="utf-8",
)
check(
    "CLI 음수 delay → 한 줄 에러",
    negative_delay.returncode == 2
    and "delay는 0 이상의 숫자여야 합니다" in negative_delay.stderr
    and "Traceback" not in negative_delay.stderr
    and "usage:" not in negative_delay.stderr,
    negative_delay.stderr,
)

verbose_bad_url = subprocess.run(
    [sys.executable, scouter_path, "not-a-url", "--verbose"],
    capture_output=True,
    text=True,
    encoding="utf-8",
)
check(
    "--verbose에서만 traceback 표시",
    verbose_bad_url.returncode == 1
    and "Traceback" in verbose_bad_url.stderr
    and "Error: 유효하지 않은 URL입니다" in verbose_bad_url.stderr,
    verbose_bad_url.stderr,
)

print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
