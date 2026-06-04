"""2차 품질선: div/span 콘텐츠 카운팅과 JS shell 판정 회귀."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from detection import analyze_html_content_profile
from rendering import judge_rendering_v01
from schemas import HttpProbe, RenderMode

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


def make_http(html):
    return HttpProbe(
        final_url="https://example.com/page",
        status_code=200,
        redirect_chain=["https://example.com/page"],
        content_type="text/html",
        encoding="utf-8",
        content_length=len(html.encode("utf-8")),
        response_headers={},
        title="Example",
        meta_description=None,
        elapsed_ms=50,
    )


print("\n=== 1) div/span 기반 정적 콘텐츠 ===")
div_static = (
    "<html><body>"
    + "".join(f"<div>Editorial paragraph {i}: this page has real readable body text.</div>" for i in range(7))
    + "</body></html>"
)
profile = analyze_html_content_profile(div_static)
check("긴 div 텍스트를 콘텐츠로 카운트", profile.div_span_nodes >= 6, profile)
j = judge_rendering_v01(div_static, make_http(div_static), [])
check("div 기반 정적 페이지 → STATIC_HTML", j.value == RenderMode.STATIC_HTML.value, j.value)


print("\n=== 2) JS shell은 body_size만으로 STATIC 처리하지 않음 ===")
big_script = "var boot = 1;" * 600
js_shell = f"""<html><body>
<header><h1>Quotes to Scrape</h1><a href="/login">Login</a></header>
<div id="root"></div>
<script>{big_script}</script>
</body></html>"""
profile = analyze_html_content_profile(js_shell)
check("JS shell script 비중 감지", profile.script_chars > 1500, profile)
check("JS shell visible text는 낮음", profile.visible_text_chars < 300, profile)
j = judge_rendering_v01(js_shell, make_http(js_shell), [])
check("큰 JS shell → CSR", j.value == RenderMode.CSR.value, j.value)


print("\n=== 3) 짧은 layout span들은 정적 콘텐츠로 부풀리지 않음 ===")
layout_only = (
    "<html><body><nav>"
    + "".join(f"<span>Menu {i}</span>" for i in range(12))
    + "</nav><div id='root'></div></body></html>"
)
profile = analyze_html_content_profile(layout_only)
check("짧은 span 메뉴는 div/span 콘텐츠 아님", profile.div_span_nodes == 0, profile)
j = judge_rendering_v01(layout_only, make_http(layout_only), [])
check("layout-only 페이지는 STATIC_HTML 아님", j.value != RenderMode.STATIC_HTML.value, j.value)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
