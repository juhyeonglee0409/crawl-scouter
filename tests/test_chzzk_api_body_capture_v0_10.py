"""CHZZK browser-observed JSON body summary tests."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api_body_summary import summarize_json_response_body
from protocol_builder import build_execution_protocol
from schemas import (
    STRONG,
    BestPath,
    BrowserApiObservation,
    Evidence,
    HttpProbe,
    Judgment,
    PlaywrightPhase2Result,
    RenderMode,
    RobotsResult,
    ScoutReport,
)

passed = failed = 0

TARGET_URL = "https://m.chzzk.naver.com/0123456789abcdef0123456789abcdef"
CHANNEL_API = "https://api.chzzk.naver.com/service/v1/channels/0123456789abcdef0123456789abcdef"
VIDEOS_API = CHANNEL_API + "/videos?sortType=LATEST&pagingType=PAGE&size=24&videoType=&page=0"


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        suffix = f" - {detail}" if detail else ""
        print(f"FAIL  {name}{suffix}")


def profile_summary(extra=None, url=CHANNEL_API, max_bytes=256_000):
    content = {
        "channelId": "0123456789abcdef0123456789abcdef",
        "channelIdHash": "0123456789abcdef0123456789abcdef",
        "channelName": "Example Channel",
        "channelDescription": "public profile text",
        "followerCount": 12345,
        "channelImageUrl": "https://img.example/profile.png",
        "openLive": False,
    }
    if extra:
        content.update(extra)
    body = json.dumps({"content": content}, ensure_ascii=False).encode("utf-8")
    return summarize_json_response_body(
        url=url,
        target_url=TARGET_URL,
        status=200,
        resource_type="xhr",
        content_type="application/json",
        headers={"content-length": str(len(body))},
        body=body,
        max_bytes=max_bytes,
    )


def vod_summary():
    body = json.dumps(
        {
            "content": {
                "data": [
                    {
                        "videoTitle": "recent VOD",
                        "categoryName": "League of Legends",
                    }
                ]
            }
        }
    ).encode("utf-8")
    return summarize_json_response_body(
        url=VIDEOS_API,
        target_url=TARGET_URL,
        status=200,
        resource_type="xhr",
        content_type="application/json",
        headers={"content-length": str(len(body))},
        body=body,
    )


def base_report(observed_apis):
    rendered_judgment = Judgment(
        RenderMode.SSR_PARTIAL.value,
        0.77,
        [
            Evidence(
                "data array winner='html.div.channel_home_vod_item__N7KA5#2' sample keys ['thumbnail', 'time', 'title', 'category']",
                STRONG,
                "required",
            )
        ],
    )
    phase2 = PlaywrightPhase2Result(
        attempted=True,
        trigger=RenderMode.CSR.value,
        ok=True,
        rendered_url=TARGET_URL,
        rendered_html_length=12000,
        rendered_title="CHZZK",
        rendered_judgment=rendered_judgment,
        observed_apis=observed_apis,
    )
    return ScoutReport(
        url=TARGET_URL,
        timestamp="2026-06-12 00:00:00",
        diagnostic_version="0.10.1",
        diagnostic_ua="CharlesSmith/0.10.1",
        delay_used=0,
        robots=RobotsResult(
            fetched=True,
            status_code=200,
            encoding_used="utf-8",
            parse_success=True,
            allowed_for_ua=True,
            crawl_delay=None,
            sitemaps=[],
            fallback_used=False,
            raw_size=20,
        ),
        http=HttpProbe(
            final_url=TARGET_URL,
            status_code=200,
            redirect_chain=[TARGET_URL],
            content_type="text/html",
            encoding="utf-8",
            content_length=500,
            response_headers={},
            title="CHZZK",
            meta_description=None,
            elapsed_ms=10,
        ),
        frameworks=[],
        rendering_judgment=Judgment(
            RenderMode.CSR.value,
            0.6,
            [Evidence("initial HTML has no direct data evidence", STRONG, "required")],
        ),
        sitemap_candidates=[],
        extra_signals={"phase2": phase2},
    )


print("\n=== 1) CHZZK channel profile body promotes API over VOD DOM ===")
profile_api = BrowserApiObservation(
    url=CHANNEL_API,
    method="GET",
    resource_type="xhr",
    status=200,
    content_type="application/json",
    body_summary=profile_summary(),
)
profile_protocol = build_execution_protocol(base_report([profile_api]))
check("profile API selected", profile_protocol.best_path == BestPath.API_DIRECT.value, profile_protocol.best_path)
check("collection source is API", profile_protocol.collection_plan.source == "api", profile_protocol.collection_plan.source)
check("channelName field present", "channelName" in profile_protocol.collection_plan.fields, profile_protocol.collection_plan.fields)
check(
    "profile json path hints present",
    "$.content.channelName" in profile_protocol.collection_plan.json_path_hints
    and "$.content.followerCount" in profile_protocol.collection_plan.json_path_hints,
    profile_protocol.collection_plan.json_path_hints,
)
check(
    "sample scalar summary present",
    profile_protocol.collection_plan.sample_record_hint.get("channelName") == "Example Channel"
    and profile_protocol.collection_plan.sample_record_hint.get("followerCount") == 12345,
    profile_protocol.collection_plan.sample_record_hint,
)


print("\n=== 2) CHZZK VOD/card-only API remains contextual ===")
vod_api = BrowserApiObservation(
    url=VIDEOS_API,
    method="GET",
    resource_type="xhr",
    status=200,
    content_type="application/json",
    body_summary=vod_summary(),
)
vod_protocol = build_execution_protocol(base_report([vod_api]))
check("VOD-only does not select API", vod_protocol.best_path != BestPath.API_DIRECT.value, vod_protocol.best_path)
check("VOD-only has no usable API candidates", vod_protocol.diagnostic_findings["api"]["usable_candidates"] == 0)
check("VOD-only stays rendered/contextual", vod_protocol.collection_plan.source == "rendered_dom")


print("\n=== 3) token/cookie/auth-like values are redacted ===")
secret_summary = profile_summary(
    extra={
        "accessToken": "abc123-secret-token",
        "cookie": "NID_AUT=raw-cookie",
        "authorization": "Bearer raw-auth",
    },
    url=CHANNEL_API + "?access_token=abc123-secret-token&size=24",
)
secret_observation = BrowserApiObservation(
    url=CHANNEL_API + "?access_token=abc123-secret-token&size=24",
    method="GET",
    resource_type="xhr",
    status=200,
    content_type="application/json",
    body_summary=secret_summary,
)
secret_dump = json.dumps(secret_observation.to_dict(), ensure_ascii=False)
check("query secret redacted", "abc123-secret-token" not in secret_dump and "redacted" in secret_dump, secret_dump)
check("cookie/auth scalar values redacted", "raw-cookie" not in secret_dump and "raw-auth" not in secret_dump, secret_dump)


print("\n=== 4) oversize and non-JSON bodies are not promoted ===")
oversize_summary = summarize_json_response_body(
    url=CHANNEL_API,
    target_url=TARGET_URL,
    status=200,
    resource_type="xhr",
    content_type="application/json",
    headers={"content-length": "100"},
    body=b'{"content": {"channelName": "too large"}}',
    max_bytes=8,
)
oversize_api = BrowserApiObservation(
    url=CHANNEL_API,
    method="GET",
    resource_type="xhr",
    status=200,
    content_type="application/json",
    body_summary=oversize_summary,
)
oversize_protocol = build_execution_protocol(base_report([oversize_api]))
check("oversize summary not captured", oversize_summary["captured"] is False, oversize_summary)
check("oversize API not promoted", oversize_protocol.best_path != BestPath.API_DIRECT.value, oversize_protocol.best_path)

non_json_summary = summarize_json_response_body(
    url=CHANNEL_API,
    target_url=TARGET_URL,
    status=200,
    resource_type="xhr",
    content_type="text/html",
    headers={},
    body=b"<html></html>",
)
check("non-JSON summary not captured", non_json_summary["captured"] is False, non_json_summary)


print("\n=== 5) existing same-domain observed JSON behavior remains ===")
generic_api = BrowserApiObservation(
    url="https://example.com/api/items",
    method="GET",
    resource_type="fetch",
    status=200,
    content_type="application/json",
)
generic_report = base_report([generic_api])
generic_report.url = "https://example.com/products"
generic_report.http.final_url = "https://example.com/products"
generic_report.extra_signals["phase2"].rendered_url = "https://example.com/products"
generic_protocol = build_execution_protocol(generic_report)
check("generic same-domain API still selected", generic_protocol.best_path == BestPath.API_DIRECT.value, generic_protocol.best_path)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)

