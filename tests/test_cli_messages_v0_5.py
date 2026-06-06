"""v0.5 CLI 메시지 검증.

리포트 본문(stdout)과 완료 안내(stderr)를 분리하기 위한 작은 회귀 테스트.
"""

import io
import os
import subprocess
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scouter
from scouter import (
    CLI_INTRO,
    CLI_INTRO_FALLBACK,
    OUTPUT_DIR_ENV,
    _auto_output_path,
    _cli_completion_message,
    _phase2_playwright_note,
    _print_cli_intro,
    _progress_label,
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


print("\n=== CLI 완료 메시지 ===")
check(
    "텍스트 리포트 완료 메시지",
    _cli_completion_message(SimpleNamespace(json=False, html=False, out=None))
    == "  Scout complete. Returning to camp.",
)
check(
    "HTML 리포트 완료 메시지",
    _cli_completion_message(SimpleNamespace(json=False, html=True, out=None)) == "  Scout complete. Returning to camp.",
)
check("JSON 출력은 완료 메시지 없음", _cli_completion_message(SimpleNamespace(json=True, html=False, out=None)) is None)
check(
    "파일 저장이면 경로 포함",
    _cli_completion_message(SimpleNamespace(json=False, html=True, out="reports\\x.html"))
    == "  HTML report saved -> reports\\x.html\n  Scout complete. Returning to camp.",
)
check(
    "JSON 파일 저장이면 완료 메시지 있음",
    _cli_completion_message(SimpleNamespace(json=True, html=False, out="reports\\x.json"))
    == "  JSON report saved -> reports\\x.json\n  Scout complete. Returning to camp.",
)

print("\n=== CLI 릴리즈 옵션/에러 ===")
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
scouter_path = os.path.join(root, "scouter.py")
version_run = subprocess.run(
    [sys.executable, scouter_path, "--version"],
    capture_output=True,
    text=True,
    encoding="utf-8",
)
check(
    "--version 출력",
    version_run.returncode == 0 and version_run.stdout.strip() == "CrawlScouter 0.8.1 (CharlesSmith)",
    version_run.stdout + version_run.stderr,
)

help_run = subprocess.run(
    [sys.executable, scouter_path, "--help"],
    capture_output=True,
    text=True,
    encoding="utf-8",
)
check("--help 동작", help_run.returncode == 0 and "--version" in help_run.stdout)

bad_url_run = subprocess.run(
    [sys.executable, scouter_path, "not-a-url"],
    capture_output=True,
    text=True,
    encoding="utf-8",
)
check(
    "잘못된 URL → 한 줄 에러",
    bad_url_run.returncode == 1
    and bad_url_run.stderr.strip() == "Error: 유효하지 않은 URL입니다"
    and "Traceback" not in bad_url_run.stderr,
    bad_url_run.stderr,
)

phase2_missing_report = SimpleNamespace(
    extra_signals={
        "phase2": SimpleNamespace(
            error="Playwright 사용 불가: playwright install chromium",
        )
    }
)
check(
    "Playwright 미설치 안내 메시지",
    _phase2_playwright_note(phase2_missing_report)
    == "Note: Playwright 미설치. Phase 2 건너뜀. 설치: playwright install chromium",
)

print("\n=== CLI 인트로 ===")


class EmojiFailStream:
    def __init__(self):
        self.parts = []

    def write(self, text):
        if "🔭" in text:
            raise UnicodeEncodeError("cp949", text, 0, 1, "emoji unsupported")
        self.parts.append(text)
        return len(text)

    def flush(self):
        pass


intro_out = io.StringIO()
_print_cli_intro(intro_out)
check("인트로 기본 출력", intro_out.getvalue().strip() == CLI_INTRO)

fallback_stream = EmojiFailStream()
_print_cli_intro(fallback_stream)
check("인트로 UnicodeEncodeError fallback", "".join(fallback_stream.parts).strip() == CLI_INTRO_FALLBACK)


def run_patched_main(argv):
    original_argv = sys.argv
    original_stdout = sys.stdout
    original_stderr = sys.stderr
    original_scout = scouter.scout
    original_format_report = scouter.format_report
    original_format_html_report = scouter.format_html_report
    original_report_to_json = scouter.report_to_json
    stdout = io.StringIO()
    stderr = io.StringIO()

    def fake_scout(*args, **kwargs):
        progress = kwargs.get("progress")
        if progress:
            progress("robots.txt 가져오는 중...")
        return SimpleNamespace(
            url="https://viewership.softc.one/",
            timestamp="2026-06-04 03:13:15",
            extra_signals={},
        )

    try:
        sys.argv = [scouter_path] + argv
        sys.stdout = stdout
        sys.stderr = stderr
        scouter.scout = fake_scout
        scouter.format_report = lambda report: "REPORT"
        scouter.format_html_report = lambda report: "HTMLREPORT"
        scouter.report_to_json = lambda report: {"ok": True}
        scouter.main()
    finally:
        sys.argv = original_argv
        sys.stdout = original_stdout
        sys.stderr = original_stderr
        scouter.scout = original_scout
        scouter.format_report = original_format_report
        scouter.format_html_report = original_format_html_report
        scouter.report_to_json = original_report_to_json
    return stdout.getvalue(), stderr.getvalue()


stdout_text, stderr_text = run_patched_main(["https://example.com"])
check("main() non-json은 인트로 표시", CLI_INTRO in stderr_text and stdout_text.strip() == "REPORT")
check(
    "main() progress는 scouting 톤",
    "scouting robots.txt       -> scoped..." in stderr_text and "robots.txt 가져오는 중" not in stderr_text,
    stderr_text,
)

stdout_json, stderr_json = run_patched_main(["https://example.com", "--json"])
check("main() --json은 인트로 미표시", CLI_INTRO not in stderr_json and "ok" in stdout_json)

check("progress robots 매핑", _progress_label("robots.txt 가져오는 중...") == "scouting robots.txt       -> scoped...")
check(
    "progress page 매핑",
    _progress_label("본문 가져오는 중 (delay 2.0초 준수)...") == "scouting page content     -> received...",
)
check(
    "progress render 매핑", _progress_label("프레임워크 마커 탐지 중...") == "scouting render signals   -> profiled..."
)
check(
    "progress access 매핑", _progress_label("차단/보안 검문 감지 중...") == "scouting access gates     -> assessed..."
)
check("progress sitemap 매핑", _progress_label("sitemap 후보 확인 중...") == "scouting sitemap routes   -> mapped...")
check("progress report 매핑", _progress_label("리포트 생성 중...") == "preparing report          -> ready...")

print("\n=== CLI 자동 저장 경로 ===")
fake_report = SimpleNamespace(url="https://viewership.softc.one/path?q=1", timestamp="2026-06-04 03:13:15")
env_path = _auto_output_path(
    fake_report, SimpleNamespace(json=False, html=True, out=None, out_dir=None), {OUTPUT_DIR_ENV: "env_out"}
)
check(
    "SCOUTER_OUTPUT_DIR HTML 파일명",
    str(env_path).endswith("env_out\\viewership_softc_one_20260604_031315.html")
    or str(env_path).endswith("env_out/viewership_softc_one_20260604_031315.html"),
    str(env_path),
)
dir_path = _auto_output_path(
    fake_report,
    SimpleNamespace(json=True, html=False, out=None, out_dir="cli_out"),
    {OUTPUT_DIR_ENV: "env_out"},
)
check(
    "--out-dir이 환경변수보다 우선",
    str(dir_path).endswith("cli_out\\viewership_softc_one_20260604_031315.json")
    or str(dir_path).endswith("cli_out/viewership_softc_one_20260604_031315.json"),
    str(dir_path),
)
explicit_path = _auto_output_path(
    fake_report,
    SimpleNamespace(json=True, html=False, out="explicit.json", out_dir="cli_out"),
    {OUTPUT_DIR_ENV: "env_out"},
)
check("--out이 최우선", str(explicit_path) == "explicit.json", str(explicit_path))

with tempfile.TemporaryDirectory() as tmp:
    old_env = os.environ.get(OUTPUT_DIR_ENV)
    os.environ[OUTPUT_DIR_ENV] = tmp
    try:
        stdout_html, stderr_html = run_patched_main(["https://viewership.softc.one/", "--html"])
    finally:
        if old_env is None:
            os.environ.pop(OUTPUT_DIR_ENV, None)
        else:
            os.environ[OUTPUT_DIR_ENV] = old_env
    expected = os.path.join(tmp, "viewership_softc_one_20260604_031315.html")
    check("환경변수 자동 저장은 stdout 미출력", stdout_html == "", stdout_html)
    check("환경변수 자동 저장 파일 생성", os.path.exists(expected), expected)
    if os.path.exists(expected):
        check("환경변수 자동 저장 내용", open(expected, encoding="utf-8").read() == "HTMLREPORT")
    check("환경변수 자동 저장 완료 메시지", expected in stderr_html, stderr_html)

with tempfile.TemporaryDirectory() as env_tmp, tempfile.TemporaryDirectory() as cli_tmp:
    old_env = os.environ.get(OUTPUT_DIR_ENV)
    os.environ[OUTPUT_DIR_ENV] = env_tmp
    try:
        stdout_auto_json, stderr_auto_json = run_patched_main(
            ["https://viewership.softc.one/", "--json", "--out-dir", cli_tmp]
        )
    finally:
        if old_env is None:
            os.environ.pop(OUTPUT_DIR_ENV, None)
        else:
            os.environ[OUTPUT_DIR_ENV] = old_env
    expected_json = os.path.join(cli_tmp, "viewership_softc_one_20260604_031315.json")
    check("--out-dir JSON 자동 저장은 stdout 미출력", stdout_auto_json == "", stdout_auto_json)
    check("--out-dir JSON 파일 생성", os.path.exists(expected_json), expected_json)
    check("--out-dir JSON 완료 메시지", expected_json in stderr_auto_json, stderr_auto_json)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
