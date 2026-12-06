import json
import re
from core.regions import cities_in
from agent.state import (
    INTENTS,
    REQUIRED,
    FIELD_LABELS,
    MONEY_FIELDS,
    FINANCE_FIELDS,
    SEARCH_FIELDS,
)

VERSION = "v3"

AMT = r"(\d[\d,]*(?:\.\d+)?\s*(?:억|만|천)\s*(?:\d[\d,]*\s*(?:만|천)?\s*)*원?|\d[\d,]*\s*원)"
GAP = r"[^\d\n]{0,6}"
# 순서 중요: 고정지출을 먼저 찾아 지운 뒤 지출을 찾는다.
LABELS = [
    ("expected_fixed_cost", r"(?:고정\s*지출|고정비|월세|관리비|통신비)"),
    ("monthly_income", r"(?:월\s*수입|수입|월급|알바비|용돈|벌이)"),
    ("monthly_expense", r"(?:월\s*지출|지출|생활비|소비)"),
    ("current_balance", r"(?:현재\s*잔액|잔액|통장\s*잔고|잔고|통장에|가진\s*돈|남은\s*돈)"),
]
JOB_WORDS = [
    "카페", "편의점", "물류", "배달", "서빙", "주방", "사무", "과외", "마트", "학원", "조교",
    "포장", "생산", "캐셔", "주유", "배송", "상하차", "도서관", "행사", "콜센터",
]
TIME_WORDS = ["새벽", "오전", "오후", "저녁", "야간", "심야"]
_LABOR_RULE_RE = re.compile(
    r"근로\s*계약서?|최저\s*임금|주휴\s*수당|근로\s*수칙|근로\s*기준|주의할\s*점|부당\s*대우|임금\s*체불"
)


def parse_won(x):
    """'40만원', '1만5천원', '150,000원', 400000 → 원 단위 정수. 읽을 수 없으면 None"""
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return int(x)
    s = str(x).replace(",", "").replace(" ", "")
    m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)억)?(?:(\d+(?:\.\d+)?)만)?(?:(\d+(?:\.\d+)?)천)?(\d+)?원?", s)
    if not m or not any(m.groups()):
        return None
    eok, man, cheon, rest = m.groups()
    total = 0.0
    if eok:
        total += float(eok) * 100_000_000
    if man:
        total += float(man) * 10_000
    if cheon:
        total += float(cheon) * 1_000
    if rest:
        total += int(rest)
    return int(total)


def _mask(t, m):
    return t[:m.start()] + " " * (m.end() - m.start()) + t[m.end():]


def extract_rules(text):
    """정규식으로 확실한 값만 뽑는다(LLM 호출 없음). 못 찾은 값은 결과에 넣지 않는다."""
    original = text or ""
    t = original
    out = {}

    m = re.search(r"고정\s*(?:지출|비)[은는이가]?\s*(?:없|0\s*원?)", t)
    if m:
        out["expected_fixed_cost"] = 0
        t = _mask(t, m)
    for key, lab in LABELS:
        if key in out:
            continue
        m = re.search(lab + GAP + AMT, t)
        if m:
            v = parse_won(m.group(1))
            if v is not None:
                out[key] = v
                t = _mask(t, m)

    m = re.search(r"시급[은는이가]?\s*" + AMT, t)
    if m:
        v = parse_won(m.group(1))
        if v is not None:
            out["desired_hourly_wage"] = v
            t = _mask(t, m)

    # 키워드 없이 금액만 나열된 경우(예: "300,000원 550,000원 50,000원 150,000원"), 남은 슬롯 순서대로 매핑
    if not any(k in out for k in ("monthly_income", "monthly_expense", "current_balance", "expected_fixed_cost")):
        raw_amts = []
        for m in re.finditer(AMT, t):
            after = t[m.end():m.end() + 3]
            if re.match(r"\s*(?:일|시간)", after):
                continue
            v = parse_won(m.group(1))
            if v is not None:
                raw_amts.append((v, m))
        order_keys = ["monthly_income", "monthly_expense", "current_balance", "expected_fixed_cost"]
        for k, (v, m) in zip(order_keys, raw_amts):
            out[k] = v
            t = _mask(t, m)

    m = re.search(r"남은\s*(?:일수\s*)?(\d+)\s*일|(\d+)\s*일\s*(?:남|뒤|후|동안)", t)
    if m:
        out["days_left"] = int(m.group(1) or m.group(2))
    m = re.search(
        r"(?:가능|쓸\s*수|할\s*수|일할)[^\d\n]{0,8}(\d+)\s*시간|(\d+)\s*시간\s*(?:정도|가량|안팎)?\s*(?:가능|일할|근무\s*가능|쓸)",
        t,
    )
    if m:
        out["available_hours"] = int(m.group(1) or m.group(2))

    found = cities_in(original)
    if found:
        out["region"] = found[0]

    days = []
    if "평일" in original:
        days.append("평일")
    if "주말" in original:
        days.append("주말")
    days += [d + "요일" for d in re.findall(r"([월화수목금토일])\s*요일", original)]
    m = re.search(r"주\s*(\d)\s*일", original)
    if m:
        days.append(f"주 {m.group(1)}일")
    if "요일" in original and "상관없" in original:
        days.append("요일 무관")
    if days:
        out["work_days"] = "·".join(dict.fromkeys(days))

    times = [w for w in TIME_WORDS if w in original]
    m = re.search(r"(\d{1,2})\s*시\s*(?:부터|~|-)\s*(\d{1,2})\s*시", original)
    if m:
        times.append(f"{m.group(1)}시~{m.group(2)}시")
    if times:
        out["work_time"] = "·".join(dict.fromkeys(times))

    for w in JOB_WORDS:
        if w in original:
            out["job_keyword"] = w
            break
    return out


def is_finance_query(text: str, current_rules: dict | None = None) -> bool:
    """이번 턴에 금융 수치를 새로 입력했거나 재무/잔액 상태를 직접 물었는지 판단한다."""
    cur = current_rules or {}
    if any(cur.get(k) is not None for k in ("monthly_income", "monthly_expense", "current_balance", "expected_fixed_cost")):
        return True
    return bool(re.search(r"재무|금융\s*상태|잔액|수지|적자|흑자|돈\s*계산|돈\s*얼마|생활비\s*점검", text or ""))


def rule_intent(text, profile, current_rules=None):
    """확실할 때만 의도를 돌려주고, 애매하면 None(→ LLM에게 맡김)."""
    t = text or ""
    cur = current_rules or {}
    cur_fin = sum(cur.get(k) is not None for k in ("monthly_income", "monthly_expense", "current_balance"))
    fin_n = sum(profile.get(k) is not None for k in ("monthly_income", "monthly_expense", "current_balance"))
    has_job = re.search(r"알바|아르바이트|채용|일자리|구인|공고|근무|파트타임", t)
    has_sch = re.search(r"장학", t)
    has_sup = re.search(r"지원\s*정책|지원금|지원\s*사업|복지|월세\s*지원|청년\s*월세|정책", t)
    has_labor_rule = _LABOR_RULE_RE.search(t)
    asked_fin = is_finance_query(t, cur)

    if cur_fin >= 2:
        return "finance_job" if (has_job or cur.get("region") or cur.get("work_days")) else "finance"
    if has_labor_rule:
        return "support"
    if has_job and re.search(r"생활비|부족|돈이|잔액|월세|급전|빠듯|쪼들", t):
        return "finance_job"
    if has_sch:
        return "scholarship"
    if has_job:
        return "job"
    if has_sup:
        return "support"
    if asked_fin and fin_n >= 2:
        return "finance"
    return None


_SYS = (
    "너는 대학생 금융·일자리 에이전트의 입력 분석기다. 사용자 문장을 분석해 아래 JSON 한 개만 출력한다. 설명·코드블록 금지.\n"
    '{"intent": "finance|finance_job|support|scholarship|job|general", "monthly_income": 정수|null, '
    '"monthly_expense": 정수|null, "current_balance": 정수|null, "expected_fixed_cost": 정수|null, '
    '"days_left": 정수|null, "region": 문자열|null, "work_days": 문자열|null, "work_time": 문자열|null, '
    '"job_keyword": 문자열|null, "desired_hourly_wage": 정수|null, "available_hours": 정수|null}\n'
    "규칙: 금액은 원 단위 정수(40만원=400000). 문장에 없는 값은 null이며 절대 추측하지 않는다.\n"
    "intent: 재무 점검만=finance, 돈 부족 상담과 일자리 탐색=finance_job, 지원정책·복지·월세 지원=support, 장학금=scholarship, "
    "알바·채용 검색=job, 그 외나 의도가 불분명=general."
)


def extract_with_llm(text):
    """로컬 LLM을 1회 호출해 의도와 값을 JSON으로 받는다. 실패하면 빈 dict."""
    try:
        from core.llm import get_llm
        out = get_llm(max_tokens=300).invoke([("system", _SYS), ("human", text)]).content
        m = re.search(r"\{.*\}", out, re.S)
        raw = json.loads(m.group(0)) if m else {}
    except Exception:
        return {}
    clean = {}
    for k, v in raw.items():
        if v in (None, "", "null"):
            continue
        if k == "intent":
            clean[k] = v if v in INTENTS else None
        elif k in MONEY_FIELDS:
            v = parse_won(v)
            if v is not None:
                clean[k] = v
        elif k in ("days_left", "available_hours"):
            try:
                clean[k] = int(v)
            except Exception:
                pass
        elif k == "region":
            f = cities_in(str(v))
            if f:
                clean[k] = f[0]
        elif k in ("work_days", "work_time", "job_keyword"):
            clean[k] = str(v).strip()
    return clean


def missing_fields(intent, profile, statewide: bool = False):
    if intent == "job":
        if statewide or profile.get("region") is not None:
            return []
        return [f for f in REQUIRED["job"] if profile.get(f) is None]
    return [f for f in REQUIRED.get(intent, []) if profile.get(f) is None]


def build_ask(intent, missing):
    if intent == "general" or not missing:
        return (
            "어떤 도움이 필요한지 조금만 더 알려 주세요.\n"
            "예) 생활비가 부족해서 알바를 찾고 싶어요 / 청년 월세 지원 알려줘 / 시흥 평일 저녁 카페 알바"
        )
    lines = "\n".join(f"- {FIELD_LABELS[f]}" for f in missing)
    msg = f"정확하게 도와드리려면 아래 정보가 더 필요해요.\n{lines}"
    if intent in ("finance", "finance_job"):
        msg += "\n금액은 '40만원'처럼 적거나, 순서대로 '30만원 55만원 5만원 15만원'처럼 띄어 써도 됩니다."
    elif intent == "job":
        msg += "\n가능하면 근무 시간대와 희망 직종도 함께 알려 주세요(경기도 전체 검색은 '경기도'라고 적어 주세요)."
    return msg


def understand(text, prev_profile=None, prev_intent=None, use_llm=True, prev_finance_profile=None):
    """사용자 입력 한 번을 해석한다.
    - finance_profile(재무 정보)은 세션 전체에 유지한다.
    - 검색 조건(region, job_keyword, work_days 등)은 되묻기(prev_intent 존재) 중이 아니면 매 새 턴 초기화한다.
    """
    text = (text or "").strip()
    rules = extract_rules(text)

    # 1) 지속 재무 프로필 복원
    finance_profile = {}
    for src in (prev_profile or {}, prev_finance_profile or {}):
        for k in FINANCE_FIELDS:
            if src.get(k) is not None:
                finance_profile[k] = src[k]
    for k in ("risk_level", "deficit", "finance"):
        if (prev_finance_profile or {}).get(k) is not None:
            finance_profile[k] = prev_finance_profile[k]

    # 2) 턴별 검색 조건: 되묻기 응답(prev_intent가 있을 때)만 이어받고, 새 질문이면 초기화
    search_profile = {}
    if prev_intent in INTENTS and prev_intent != "general" and prev_profile:
        for k in SEARCH_FIELDS:
            if prev_profile.get(k) is not None:
                search_profile[k] = prev_profile[k]

    statewide = bool(re.search(r"경기도|전체", text) and not cities_in(text))
    if statewide:
        search_profile.pop("region", None)
        search_profile.pop("job_keyword", None)
    if "job_keyword" not in rules and re.search(r"알바|아르바이트|일자리|공고", text):
        search_profile.pop("job_keyword", None)

    combined_for_intent = {**finance_profile, **search_profile, **rules}
    intent = rule_intent(text, combined_for_intent, current_rules=rules)
    if intent is None and prev_intent in INTENTS and prev_intent != "general" and rules:
        intent = prev_intent                    # 되묻기에 대한 짧은 답변이면 이전 의도 유지

    llm, llm_used = {}, False
    if intent is None and use_llm and text:
        llm, llm_used = extract_with_llm(text), True
        intent = llm.get("intent")
    if intent not in INTENTS:
        intent = "general"

    # 규칙이 LLM보다 우선
    for src in (llm, rules):
        for k, v in src.items():
            if k == "intent" or v is None:
                continue
            if k in FINANCE_FIELDS:
                finance_profile[k] = v
            elif k in SEARCH_FIELDS:
                search_profile[k] = v

    profile = {**finance_profile, **search_profile}
    missing = missing_fields(intent, profile, statewide=statewide)
    ask = build_ask(intent, missing) if (missing or intent == "general") else None

    show_finance = (intent in ("finance", "finance_job")) or is_finance_query(text, rules)

    return {
        "intent": intent,
        "turn_intent": intent,
        "finance_profile": finance_profile,
        "profile": profile,
        "search_region": search_profile.get("region"),
        "search_job_type": search_profile.get("job_keyword"),
        "search_work_days": search_profile.get("work_days"),
        "search_work_time": search_profile.get("work_time"),
        "statewide": statewide,
        "show_finance": show_finance,
        "new_fields": rules,
        "missing": missing,
        "ask": ask,
        "topic": text,
        "llm_used": llm_used,
    }
