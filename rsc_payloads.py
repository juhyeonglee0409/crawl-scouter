"""Next.js RSC payload candidate extraction."""

from __future__ import annotations

import json
import re
from typing import Any

from schemas import RscPayloadCandidate

NEXT_PUSH_RE = re.compile(
    r"<script\b[^>]*>\s*self\.__next_f\.push\((.*?)\)\s*;?\s*</script>",
    re.DOTALL | re.IGNORECASE,
)


def rsc_push_count(html: str) -> int:
    return len(NEXT_PUSH_RE.findall(html or ""))


def extract_rsc_payload_candidates(html: str) -> list[RscPayloadCandidate]:
    payloads = extract_rsc_payload_arrays(html)
    candidates: list[RscPayloadCandidate] = []
    for index, payload in enumerate(payloads):
        if not isinstance(payload, list):
            continue
        keys = sorted({str(k) for row in payload if isinstance(row, dict) for k in row.keys()})
        types = sorted({str(row.get("type")) for row in payload if isinstance(row, dict) and "type" in row})
        candidates.append(
            RscPayloadCandidate(
                index=index,
                rows=len(payload),
                keys=keys,
                types=types,
                classification=classify_payload(keys),
            )
        )
    return candidates


def extract_rsc_payload_arrays(html: str) -> list[list[Any]]:
    texts: list[str] = []
    for block in NEXT_PUSH_RE.findall(html or ""):
        try:
            value = json.loads(block)
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if isinstance(value, list) and len(value) > 1 and isinstance(value[1], str):
            texts.append(value[1])
    return _extract_arrays_after_key("\n".join(texts), '"payload"')


def classify_payload(keys: list[str]) -> str:
    keyset = set(keys)
    if {"liveChannels", "liveViews", "chatCount", "type", "createdAt"} <= keyset and "category" not in keyset:
        return "platform_timeseries"
    if "rank" in keyset and "streamId" in keyset:
        return "live_stream_ranking"
    if "maxLiveViews" in keyset:
        return "peak_stream_ranking"
    if "category" in keyset and "liveChannels" in keyset:
        return "category_ranking"
    return "rsc_payload"


def _extract_arrays_after_key(text: str, key: str) -> list[list[Any]]:
    out: list[list[Any]] = []
    start = 0
    while True:
        key_pos = text.find(key, start)
        if key_pos < 0:
            break
        colon_pos = text.find(":", key_pos + len(key))
        array_pos = text.find("[", colon_pos)
        if colon_pos < 0 or array_pos < 0:
            break
        end_pos = _matching_array_end(text, array_pos)
        if end_pos is None:
            break
        raw = text[array_pos : end_pos + 1]
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError, json.JSONDecodeError):
            start = end_pos + 1
            continue
        if isinstance(parsed, list):
            out.append(parsed)
        start = end_pos + 1
    return out


def _matching_array_end(text: str, start: int) -> int | None:
    depth = 0
    in_string = False
    escaped = False
    for pos in range(start, len(text)):
        char = text[pos]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return pos
    return None
