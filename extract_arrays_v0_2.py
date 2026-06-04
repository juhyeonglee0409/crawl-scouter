"""HTML → 배열 후보 추출 (v0.2 — find_big_array의 앞단).

find_big_array는 '이미 추출된 배열 후보들'을 받아 점수를 매긴다.
이 모듈은 그 앞단 — 실제 HTML에서 배열 후보들을 파내는 일을 한다.

흐름:
  1. <script> 태그들을 찾는다 (selectolax)
  2. 데이터가 든 script를 고른다 (__NEXT_DATA__, __next_f, __NUXT__, JSON-LD)
  3. 그 안의 텍스트를 JSON으로 파싱한다 (__next_f는 중첩이라 2단계 파싱)
  4. 파싱한 구조를 재귀로 훑어 'dict들의 배열'을 모두 찾는다
  5. 후보 목록 {경로: 배열}으로 만들어 find_big_array에 넘긴다

명세 §3.4·§3.5. 데이터 위치: NEXT_FLIGHT/NEXT_DATA/NUXT/JSON_LD.
"""

import json
from typing import Any

from selectolax.parser import HTMLParser

# 데이터를 담는 것으로 알려진 script 마커 (명세 §3.4)
SCRIPT_MARKERS = {
    "__NEXT_DATA__": "next_data",  # Next.js Pages Router (<script id="__NEXT_DATA__">)
    "self.__next_f": "next_flight",  # Next.js App Router (Server Components)
    "__next_f": "next_flight",
    "window.__NUXT__": "nuxt",
    "__NUXT__": "nuxt",
    "__INITIAL_STATE__": "react_state",
}

# dict들의 배열로 인정할 최소 길이 (1~2개짜리는 데이터 목록으로 보기 약함)
MIN_ARRAY_LEN = 3


def _walk_for_arrays(obj: Any, path: str, found: list[tuple[str, list]], depth: int = 0, max_depth: int = 12) -> None:
    """파싱된 JSON 구조를 재귀로 훑어 'dict들의 배열'을 모은다.

    - 리스트인데 원소 다수가 dict면 → 데이터 배열 후보로 채집.
    - 리스트/딕셔너리 내부도 계속 파고든다(중첩 데이터 대비).
    - 문자열인데 JSON처럼 생겼으면 한 번 더 파싱 시도(__next_f 중첩 대비).
    """
    if depth > max_depth:
        return

    if isinstance(obj, list):
        # dict 원소 비율 확인
        dict_count = sum(1 for x in obj if isinstance(x, dict))
        if len(obj) >= MIN_ARRAY_LEN and dict_count >= max(2, len(obj) // 2):
            found.append((path, obj))
        # 원소 안으로도 계속 파고든다
        for i, x in enumerate(obj):
            _walk_for_arrays(x, f"{path}[{i}]", found, depth + 1, max_depth)

    elif isinstance(obj, dict):
        for k, v in obj.items():
            _walk_for_arrays(v, f"{path}.{k}" if path else str(k), found, depth + 1, max_depth)

    elif isinstance(obj, str):
        # __next_f 같은 중첩: 문자열 안에 또 JSON이 든 경우
        s = obj.strip()
        if len(s) > 20 and (s.startswith("[") or s.startswith("{")):
            try:
                inner = json.loads(s)
                _walk_for_arrays(inner, f"{path}<json>", found, depth + 1, max_depth)
            except (json.JSONDecodeError, ValueError):
                pass  # JSON 아니면 그냥 문자열, 무시


def _try_parse_json(text: str) -> Any:
    """텍스트를 JSON으로 파싱 시도. 실패하면 None."""
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None


def _extract_html_repeated(tree: Any, found: list[tuple[str, list]], min_repeat: int = 3) -> None:
    """HTML 구조에 든 데이터 추출 (형태 A — script JSON이 아닌 경우).

    원리: '같은 class를 가진 형제 요소가 여러 개 반복'되면 데이터 목록으로 본다.
    예: <div class="quote">가 10개 → 명언 목록. <article class="product_pod"> 20개 → 상품.
    각 반복 요소 안에서 텍스트 조각들을 뽑아 dict로 만들어, script JSON 배열과
    같은 형태로 find_big_array에 넘긴다.

    명세 §3.5 "데이터 위치: HTML table / script JSON / ..." 중 HTML 쪽을 담당.
    """
    from collections import Counter

    # 1) 어떤 (태그, class) 조합이 많이 반복되나 센다
    combo_counter: Counter = Counter()
    combo_nodes: dict = {}
    for node in tree.css("div, article, li, tr"):
        cls = node.attributes.get("class")
        if not cls:
            continue
        # class 문자열을 통째로 키로 (난수 class 회피 위해 전체 비교)
        tag = node.tag
        key = (tag, cls.strip())
        combo_counter[key] += 1
        combo_nodes.setdefault(key, []).append(node)

    # 2) 충분히 반복된 조합만 데이터 후보로
    for (tag, cls), count in combo_counter.items():
        if count < min_repeat:
            continue
        nodes = combo_nodes[(tag, cls)]
        items = []
        for n in nodes:
            item = _html_node_to_dict(n)
            if item:
                items.append(item)
        # 추출된 dict가 충분하고, 항목들이 내용을 가질 때만
        if len(items) >= min_repeat:
            label = f"html.{tag}.{cls.strip().replace(' ', '_')[:30]}"
            found.append((label, items))


def _html_node_to_dict(node: Any) -> dict[str, str]:
    """반복 요소 하나를 dict로 변환.

    요소 안의 의미있는 하위 텍스트를, 그 하위 요소의 속성/class/tag를 키로 삼아 모은다.
    예: <div class="quote"><span class="text">..</span><small class="author">..</small></div>
        → {"text": "..", "author": ".."}
    개선: title/alt 속성, class명의 의미부분(price_color→price) 우선. 태그명 단독은 후순위.
    """
    # class 토큰을 가치 키로 정규화하는 매핑 (price_color→price 등)
    CLASS_HINTS = {
        "price": "price",
        "cost": "price",
        "amount": "price",
        "title": "title",
        "name": "name",
        "author": "author",
        "rating": "rating",
        "star": "rating",
        "score": "rating",
        "text": "text",
        "desc": "description",
        "content": "content",
        "date": "date",
        "time": "time",
        "stock": "availability",
        "avail": "availability",
        "category": "category",
        "tag": "tag",
        "image": "image",
        "img": "image",
        "thumb": "thumbnail",
    }

    def _norm_key(raw: str) -> str | None:
        """class/속성 문자열에서 의미 키를 뽑는다. 못 찾으면 None."""
        low = raw.lower()
        for hint, mapped in CLASS_HINTS.items():
            if hint in low:
                return mapped
        return None

    result: dict[str, str] = {}
    # 1) 링크의 title 속성 (books: <a title="Book Title">) — 강한 이름 신호
    for a in node.css("a"):
        t = a.attributes.get("title")
        if t and t.strip() and "name" not in result:
            result["name"] = t.strip()
            break

    # 2) 이미지 alt — 이름/설명 신호
    for img in node.css("img"):
        alt = img.attributes.get("alt")
        if alt and alt.strip() and "name" not in result:
            result["name"] = alt.strip()
            break

    # 3) 하위 텍스트 요소들 — class를 가치 키로 정규화
    for child in node.css("*"):
        text = child.text(deep=False, strip=True)
        if not text or len(text) > 300:
            continue
        itemprop = child.attributes.get("itemprop")
        cls = child.attributes.get("class")
        key = None
        if itemprop:
            key = itemprop.lower()
        elif cls:
            key = _norm_key(cls)  # price_color → price
            if key is None:
                key = cls.strip().split()[0]  # 폴백: class 첫 토큰
        # 태그명 단독(a, span 등)은 키로 쓰지 않음 — 노이즈 유발
        if key and key not in result:
            result[key] = text
    return result


def extract_array_candidates(html: str) -> dict[str, list]:
    """HTML에서 데이터 배열 후보들을 추출. {경로라벨: 배열} 반환.

    find_big_array에 그대로 넘길 수 있는 형태.
    """
    tree = HTMLParser(html)
    candidates: dict[str, list] = {}
    found: list[tuple[str, list]] = []

    # --- 1) JSON-LD: <script type="application/ld+json"> ---
    for node in tree.css('script[type="application/ld+json"]'):
        text = node.text(deep=True, strip=True)
        if not text:
            continue
        parsed = _try_parse_json(text)
        if parsed is not None:
            _walk_for_arrays(parsed, "jsonld", found)
            # 단일 객체(상세 페이지의 단일 상품/기사 등)도 데이터.
            # @type가 있고 의미 키를 가진 단일 dict면 길이-1 배열로 후보 등록.
            # 예: {"@type":"Product", "name":"X", "offers":{...}}
            if isinstance(parsed, dict) and "@type" in parsed:
                found.append(("jsonld_single", [parsed]))
            elif isinstance(parsed, list):
                # JSON-LD가 객체 배열인 경우도 자주 있음 — _walk_for_arrays가 잡았지만
                # 짧은(< MIN_ARRAY_LEN) 배열은 놓쳤을 수 있으므로 명시 등록
                if len(parsed) < MIN_ARRAY_LEN and all(isinstance(x, dict) for x in parsed):
                    found.append(("jsonld_short", parsed))

    # --- 2) __NEXT_DATA__: <script id="__NEXT_DATA__"> (깔끔한 JSON) ---
    for node in tree.css("script#__NEXT_DATA__"):
        text = node.text(deep=True, strip=True)
        parsed = _try_parse_json(text)
        if parsed is not None:
            _walk_for_arrays(parsed, "next_data", found)

    # --- 3) 인라인 script 본문에서 마커 기반 추출 (__next_f, __NUXT__ 등) ---
    for node in tree.css("script"):
        body = node.text(deep=True) or ""
        if not body:
            continue
        # 마커가 있는 script만 대상 (전부 파싱하면 느리고 노이즈 많음)
        if not any(m in body for m in ("__next_f", "__NUXT__", "__INITIAL_STATE__")):
            continue
        # script 본문에서 JSON 배열/객체로 보이는 덩어리를 추출 시도
        for chunk in _extract_json_chunks(body):
            parsed = _try_parse_json(chunk)
            if parsed is not None:
                _walk_for_arrays(parsed, "inline", found)

    # --- 3.5) HTML 구조형 데이터 (반복 요소 — 형태 A) ---
    # script JSON이 없거나 부족한 옛날식 SSR(quotes/books 등) 대비.
    _extract_html_repeated(tree, found)

    # --- 4) 중복 제거 + 후보 dict로 정리 ---
    seen_ids = set()
    idx = 0
    for path, arr in found:
        key = id(arr)
        if key in seen_ids:
            continue
        seen_ids.add(key)
        label = f"{path}#{idx}"
        candidates[label] = arr
        idx += 1

    return candidates


def _scan_one_balanced(text: str, start: int) -> str | None:
    """start의 여는 괄호부터 짝 맞는 닫는 괄호까지 반환. 문자열 상태를 추적한다.

    [머지: pro의 string-aware 파서] 동기 버전은 괄호만 세서 JSON 문자열 값 안의
    ] / } (예: "name":"a]b")에 depth가 어긋나 배열이 잘렸다. 이 버전은 문자열
    안(in_str)과 이스케이프(esc)를 추적해 문자열 내부 괄호를 무시한다.
    """
    opener = text[start]
    closer = "]" if opener == "[" else "}"
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None  # 짝 안 맞음(잘린 입력)


def _extract_json_chunks(text: str) -> list[str]:
    """script 본문에서 JSON처럼 생긴 배열/객체 덩어리를 뽑아낸다.

    [머지] string-aware 스캐너 사용 — 문자열 값 안의 괄호에 안 깨짐.
    완벽한 파싱이 아니라 '후보 덩어리' 1차 채집. 파싱 실패는 위에서 걸러짐.
    """
    chunks = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in "[{":
            chunk = _scan_one_balanced(text, i)
            if chunk is not None:
                if len(chunk) > 40:
                    chunks.append(chunk)
                i += len(chunk)
                continue
        i += 1
    return chunks


# ============================================================
# SSR_FULL vs PARTIAL 보조 신호 탐지 (§3.4 / §3.6)
# ============================================================

# "더 있다"를 뜻하는 키들 (페이지네이션 신호)
PAGINATION_SIGNAL_KEYS = {
    "hasmore",
    "hasnext",
    "hasnextpage",
    "nextpage",
    "nextcursor",
    "next",
    "haspreviouspage",
    "totalpages",
    "pagecount",
}
# 전체 개수를 뜻하는 키들
TOTAL_COUNT_KEYS = {
    "totalcount",
    "total",
    "totalresults",
    "totalitems",
    "count",
    "totalelements",
    "resultcount",
    "numfound",
}


def detect_completeness_signals(html: str, winner_arr_len: int) -> dict:
    """첫 HTML이 데이터 전체(FULL)인지 일부(PARTIAL)인지 가르는 보조 신호 탐지.

    반환: {
      verdict: "full" | "partial" | "unknown",
      reason: 설명,
      total_count: 발견된 전체 개수 (없으면 None),
      pagination_signals: 발견된 페이지네이션 키들,
    }
    규칙:
      - totalCount 발견 & winner 길이 < totalCount → PARTIAL (일부만 받음)
      - hasMore/nextPage 등 '더 있음' 신호 → PARTIAL
      - 그런 신호 없음 → 단정 못 함(unknown 또는 full 약하게)
    """
    tree = HTMLParser(html)
    found_total = None
    found_signals = []

    # 모든 script/JSON 텍스트에서 신호 키를 찾는다 (간단히 정규식+JSON 파싱 병행)
    import re as _re

    # 1) JSON 구조 안에서 키-값 찾기 (정확)
    blobs = []
    for node in tree.css("script"):
        body = node.text(deep=True) or ""
        if any(k in body.lower() for k in (list(TOTAL_COUNT_KEYS) + list(PAGINATION_SIGNAL_KEYS))):
            blobs.append(body)

    text_all = "\n".join(blobs)

    # totalCount류: "totalCount": 12345 패턴
    for key in TOTAL_COUNT_KEYS:
        m = _re.search(rf'"{key}"\s*:\s*(\d+)', text_all, _re.IGNORECASE)
        if m:
            val = int(m.group(1))
            # count는 winner 길이와 같으면 '현재 페이지 개수'일 뿐이라 제외
            if key == "count" and val == winner_arr_len:
                continue
            found_total = val
            break

    # hasMore류: "hasMore": true / "hasNextPage": true
    for key in PAGINATION_SIGNAL_KEYS:
        m = _re.search(rf'"{key}"\s*:\s*(true|"[^"]+"|\d+)', text_all, _re.IGNORECASE)
        if m:
            v = m.group(1).lower()
            # false/null/0이면 '더 없음' 신호라 제외
            if v not in ("false", "null", "0", '"0"'):
                found_signals.append(key)

    # --- 텍스트형 전체개수/페이지 신호 (JSON 키가 아니라 렌더링 텍스트에 있는 경우) ---
    # books: "1000 results - showing 1 to 20", 일반: "Page 1 of 50", "of 1,234 results"
    # JSON에서 못 찾았을 때만 텍스트를 본다 (JSON이 더 신뢰도 높음).
    if found_total is None:
        visible_text = tree.body.text(strip=True) if tree.body else ""
        # 패턴1: "1000 results" / "1,234 results" / "of 1000 items"
        m = _re.search(r"([\d,]{2,})\s*(results|items|products|개|건)", visible_text, _re.IGNORECASE)
        if m:
            num = int(m.group(1).replace(",", ""))
            if num > winner_arr_len:
                found_total = num
        # 패턴2: "showing 1 to 20" / "1 - 20 of 1000" — 보여주는 범위 < 전체
        if found_total is None:
            m = _re.search(r"showing\s+\d+\s+to\s+(\d+)\s+of\s+([\d,]+)", visible_text, _re.IGNORECASE)
            if m:
                found_total = int(m.group(2).replace(",", ""))
        # 패턴3: "Page 1 of 50" — 페이지가 여러 장 = 더 있음
        if found_total is None:
            m = _re.search(r"page\s+\d+\s+of\s+(\d+)", visible_text, _re.IGNORECASE)
            if m and int(m.group(1)) > 1:
                found_signals.append(f"page_of_{m.group(1)}")

    # 판정
    if found_total is not None and winner_arr_len < found_total:
        return {
            "verdict": "partial",
            "total_count": found_total,
            "pagination_signals": found_signals,
            "reason": f"받은 배열({winner_arr_len}) < 전체({found_total}) → 일부만",
        }
    if found_signals:
        return {
            "verdict": "partial",
            "total_count": found_total,
            "pagination_signals": found_signals,
            "reason": f"'더 있음' 신호 발견: {found_signals}",
        }
    if found_total is not None and winner_arr_len >= found_total:
        return {
            "verdict": "full",
            "total_count": found_total,
            "pagination_signals": [],
            "reason": f"받은 배열({winner_arr_len}) >= 전체({found_total}) → 전부",
        }
    return {
        "verdict": "unknown",
        "total_count": None,
        "pagination_signals": [],
        "reason": "totalCount/페이지네이션 신호 없음 → FULL/PARTIAL 단정 불가",
    }
