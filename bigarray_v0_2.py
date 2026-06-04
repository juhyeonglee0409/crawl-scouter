"""_find_big_array — 데이터 배열 선택 점수 코어 (v0.2).

명세 §3.4 선택규칙: "큰 배열"만으로 고르면 오탐 많음(i18n·config·광고).
길이 단독 금지. 다음 신호를 종합 점수화:
  1. 스키마 균일함  — 항목들이 같은 키 구조를 공유하나
  2. 의미 있는 키    — name/title/id/price 등 수집가치 키가 있나 (config성 키는 감점)
  3. 값 분포        — 값이 다양한가(실데이터) 단조로운가(플래그/문자열만)

이번 조각은 1·2·3 신호. totalCount 일치(신호 4)는 페이지네이션 의존이라 다음 조각.
"""

from typing import Any

# ============================================================
# 신호 1 — 스키마 균일함
# ============================================================


def score_schema_uniformity(arr: list[Any]) -> float:
    """항목들이 같은 키 집합을 공유하는 정도. 0.0 ~ 1.0.

    - 객체(dict)가 아닌 항목(문자열·숫자 등)은 키가 없음 → 균일함 점수 깎임.
    - 모든 객체가 똑같은 키 집합 → 1.0.
    - 키 집합이 제각각 → 낮아짐.

    측정법: 가장 흔한 키 집합을 기준으로, 그 키들을 평균적으로 얼마나 공유하는지.
    """
    if not arr:
        return 0.0

    # 각 항목이 가진 키 집합을 모은다. dict가 아니면 빈 집합.
    key_sets = []
    for item in arr:
        if isinstance(item, dict):
            key_sets.append(frozenset(item.keys()))
        else:
            key_sets.append(frozenset())  # 문자열·숫자 등은 키 없음

    # dict인 항목이 하나도 없으면(예: ["pizza","sushi"]) 균일함 0.
    dict_items = [ks for ks in key_sets if ks]
    if not dict_items:
        return 0.0

    # 기준 키 집합 = 가장 많이 등장한 키 집합
    from collections import Counter

    most_common_keys, _ = Counter(key_sets).most_common(1)[0]
    if not most_common_keys:
        return 0.0

    # 각 항목이 기준 키들을 얼마나 갖고 있나 → 평균
    total = 0.0
    for ks in key_sets:
        if not ks:
            continue  # 비-dict 항목은 0점으로 평균에 반영
        overlap = len(ks & most_common_keys) / len(most_common_keys)
        total += overlap
    return total / len(arr)  # 전체 항목 수로 나눔(비-dict도 분모에 포함 → 섞이면 감점)


# ============================================================
# 신호 2 — 의미 있는 키
# ============================================================

# 수집 가치가 높은 키 (사람이 긁고 싶어하는 콘텐츠성 이름표)
# [웹서치 보강] Schema.org Product/Offer 표준 필드 + 일반 데이터 키.
# 키는 소문자로 비교되므로(score_meaningful_keys의 k.lower()) 여기도 소문자.
# camelCase 표준키(ratingValue 등)는 소문자로 펼쳐 넣음(ratingvalue).
VALUABLE_KEYS = {
    # 일반 식별/콘텐츠
    "name",
    "title",
    "id",
    "label",
    "description",
    "content",
    "text",
    "author",
    "publisher",
    "category",
    "date",
    "time",
    "url",
    "link",
    "address",
    # 가격/거래 (Schema.org Offer)
    "price",
    "pricecurrency",
    "currency",
    "amount",
    "availability",
    "lowprice",
    "highprice",
    "offercount",
    "itemcondition",
    # 평점/리뷰 (Schema.org AggregateRating)
    "rating",
    "ratingvalue",
    "reviewcount",
    "ratingcount",
    "score",
    "review",
    "reviewbody",
    # 상품 식별자 (Schema.org Product)
    "sku",
    "gtin",
    "mpn",
    "brand",
    "model",
    # 미디어/속성
    "image",
    "thumbnail",
    "images",
    "material",
    "weight",
    # 주의: 'size'와 'color'는 NOISE_KEYS와 충돌해 의도치 않은 0점 상쇄를 만들었음.
    # 데이터 배열의 변별력은 name·price·brand·sku 등 다른 키로 충분하므로
    # 이 둘은 NOISE 쪽만 유지(광고 슬롯의 'size 728x90', 'color #fff' 패턴 차단).
    # 의류 사이트도 'size'/'color'만으로 판정되는 경우 없음.
    # 수량/통계
    "count",
    "views",
    "follower",
    "followercount",
    "fancount",
    # 도메인 예시 (음식배달 등)
    "cuisine",
    "deliveryfee",
    # 한국어 키 — 한국 사이트(특히 카카오·네이버 자체 프레임워크)는
    # 영어 키 대신 한국어를 그대로 쓰는 경우가 흔함. Schema.org 매핑과 같은 의미.
    "이름",
    "제목",
    "상품명",
    "가격",
    "할인가",
    "정가",
    "평점",
    "리뷰수",
    "리뷰",
    "후기",
    "별점",
    "카테고리",
    "분류",
    "브랜드",
    "상세설명",
    "설명",
    "주소",
    "지역",
    "위치",
    "전화",
    "연락처",
    "사진",
    "이미지",
    "썸네일",
    "조회수",
    "팔로워",
}

# 설정·광고·시스템성 키 (데이터가 아닌 운영값)
NOISE_KEYS = {
    "key",
    "value",
    "enabled",
    "disabled",
    "slot",
    "size",
    "campaignid",
    "color",
    "zoom",
    "width",
    "height",
    "zindex",
    "visible",
    "config",
    "flag",
    "type",
    "mode",
    "provider",
    "default",
    "isvisible",
}


def score_meaningful_keys(arr: list[Any]) -> float:
    """배열 항목들의 키가 얼마나 '수집 가치' 있는지. 0.0 ~ 1.0.

    - 가치 키(name/price/rating...) 비중이 높으면 ↑
    - 노이즈 키(key/slot/enabled...) 비중이 높으면 ↓
    측정법: 첫 dict 항목의 키들을 가치/노이즈로 분류해 점수화.
    """
    # dict 항목 하나를 대표로 (스키마 균일하다는 전제 하에 첫 dict면 충분)
    sample = next((x for x in arr if isinstance(x, dict)), None)
    if sample is None:
        return 0.0  # 객체가 아예 없으면 (searchTerms) 가치 키도 없음

    keys = {k.lower() for k in sample.keys()}
    if not keys:
        return 0.0

    valuable = len(keys & VALUABLE_KEYS)
    noise = len(keys & NOISE_KEYS)

    # 가치 키 '비율'만 보면 문제가 생긴다.
    # 예: 메뉴 후보(name/url 2개)와 실제 상품 후보(name/price/brand/sku/... 다수)가
    # 둘 다 100% 가치 키이면 동점이 되어, 더 단순한 후보가 winner가 될 수 있다.
    # 그래서 (1) 가치/노이즈 비율과 (2) 가치 키 개수 보너스를 평균낸다.
    ratio_score = max(0.0, (valuable - noise) / len(keys))
    count_bonus = min(valuable / 4.0, 1.0)
    score = (ratio_score + count_bonus) / 2.0
    return max(0.0, score)


# ============================================================
# 신호 3 — 값 분포 (값이 다양한가 단조로운가)
# ============================================================


def score_value_diversity(arr: list[Any]) -> float:
    """배열에 담긴 값들이 얼마나 다양한지. 0.0 ~ 1.0.

    실데이터는 값 타입이 섞이고(텍스트+숫자+불리언) 내용도 제각각.
    함정은 값이 한 종류로 쏠리거나(전부 불리언/전부 짧은 문자열) 단조롭다.

    측정: dict 항목들의 모든 값을 모아
      (a) 타입 다양성 — str/number/bool 등 몇 종류가 섞였나
      (b) 숫자 값이 실제로 분포하나 (전부 같은 값/플래그가 아닌가)
    두 가지를 종합.
    """
    dict_items = [x for x in arr if isinstance(x, dict)]
    if not dict_items:
        return 0.0

    # 모든 값을 한 곳에 모은다
    values: list[object] = []
    for d in dict_items:
        values.extend(d.values())
    if not values:
        return 0.0

    # (a) 타입 다양성: bool/int·float/str 중 몇 종류가 나타나나
    types = set()
    for v in values:
        if isinstance(v, bool):
            types.add("bool")  # bool은 int의 하위라 먼저 체크
        elif isinstance(v, (int, float)):
            types.add("number")
        elif isinstance(v, str):
            types.add("str")
        elif isinstance(v, (dict, list)):
            types.add("nested")
        elif v is None:
            types.add("null")
        else:
            types.add("other")
    type_score = min(1.0, len(types) / 3.0)  # 3종류 이상 섞이면 만점

    # (b) 값 고유성: 평면 값(str/number/bool/null)만으로 측정.
    # 중첩 dict/list는 str() 변환 시 메모리 표현이 달라 거짓 고유성을 만들거나
    # 같은 구조라도 다르게 보일 수 있어 신뢰할 수 없음. 평면 값만 고유성 평가.
    flat_values = [v for v in values if isinstance(v, (str, int, float, bool)) or v is None]
    if not flat_values:
        # 모든 값이 중첩 구조 — 고유성 판정 보류, 타입 점수만 반영
        return type_score * 0.5

    uniq = len(set(str(v) for v in flat_values))
    uniqueness = uniq / len(flat_values)  # 1.0이면 전부 다른 값

    # 평면 값 표본이 너무 적으면(예: 항목당 평면 값 1개) uniqueness가
    # 거짓 부풀려질 수 있음. 항목 수와 평면 값 수의 비율로 신뢰도 가중.
    # 항목당 평면 값이 1개 미만이면 uniqueness를 절반으로 깎음.
    items_count = len(dict_items)
    flat_per_item = len(flat_values) / items_count if items_count else 0
    if flat_per_item < 1.5:
        uniqueness *= 0.5

    # 두 신호 평균
    return (type_score + uniqueness) / 2.0


# ============================================================
# 종합 — find_big_array: 후보 중 데이터 배열 선택
# ============================================================

# 가중치: 의미키가 정답/함정을 가장 잘 가르므로 2배. 나머지는 보조라 1배.
W_SCHEMA = 1.0
W_KEYS = 2.0
W_VALUES = 1.0

# 승자가 이 점수에 못 미치면 "데이터 배열 아님"으로 강등.
# 설계 §10.4 — 모든 가점 합산 후에도 confidence < 0.3이면 UNKNOWN.
# 이 임계값은 점수 분포로 잡음: 광고/i18n 후보가 보통 0.1~0.25 사이.
SCORE_THRESHOLD = 0.30


def score_candidate(arr: list[Any]) -> dict:
    """배열 후보 하나에 종합 점수 + 신호별 내역(evidence)을 매긴다."""
    s_schema = score_schema_uniformity(arr)
    s_keys = score_meaningful_keys(arr)
    s_values = score_value_diversity(arr)
    total = W_SCHEMA * s_schema + W_KEYS * s_keys + W_VALUES * s_values
    # 0~1로 정규화 (가중치 합이 4.0이므로)
    normalized = total / (W_SCHEMA + W_KEYS + W_VALUES)
    return {
        "score": normalized,
        "evidence": {
            "schema_uniformity": round(s_schema, 3),
            "meaningful_keys": round(s_keys, 3),
            "value_diversity": round(s_values, 3),
        },
        "length": len(arr),
    }


def find_big_array(candidates: dict[str, list]) -> dict:
    """여러 배열 후보 중 '데이터 배열'을 선택. 명세 §3.4.

    입력: {이름: 배열} 형태의 후보들
    출력: {
      winner: 1등 후보 이름 (또는 None — 강등 시),
      winner_score: 점수,
      below_threshold: 강등 사유 ("low_score" | "no_meaningful_keys" | None),
      ranked: 점수 내림차순 전체 목록 [(이름, 점수, evidence, 길이), ...],
    }
    명세 정신: 1등을 데이터로, 나머지는 '기타 배열 후보'로 표기(침묵 안 함).

    강등 조건 (둘 중 하나라도 해당하면 winner=None):
      1. 1등 점수 < SCORE_THRESHOLD (설계 §10.4 confidence<0.3과 정렬)
      2. 1등의 meaningful_keys = 0 (콘텐츠성 키가 하나도 없으면 데이터 아님)
    """
    scored = []
    for name, arr in candidates.items():
        result = score_candidate(arr)
        scored.append((name, result["score"], result["evidence"], result["length"]))

    # 점수 내림차순 정렬
    scored.sort(key=lambda x: x[1], reverse=True)

    if not scored:
        return {"winner": None, "winner_score": 0.0, "below_threshold": "no_candidates", "ranked": []}

    top_name, top_score, top_evidence, _ = scored[0]
    reason = None
    if top_score < SCORE_THRESHOLD:
        reason = "low_score"
    elif top_evidence["meaningful_keys"] == 0:
        # 콘텐츠성 키(name·price·title·이름·가격 등)가 하나도 없으면 데이터 아님 —
        # 시스템 설정/플래그 배열일 가능성 높음. schema 균일 + 값 다양해도 강등.
        reason = "no_meaningful_keys"

    return {
        "winner": None if reason else top_name,
        "winner_score": top_score,
        "below_threshold": reason,
        "ranked": scored,
    }
