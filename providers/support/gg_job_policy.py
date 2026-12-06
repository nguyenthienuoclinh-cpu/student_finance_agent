import datetime
import re
from core.base import SearchProvider, SearchResult, ProviderResponse
from core.registry import register
from core.api_guard import guarded_get, cached_json, get_key, gg_code
from core.regions import cities_in
import config

VERSION = "v2"
CACHE_TTL = 6 * 3600

TARGET_KEYWORDS = (
    "청년", "대학생", "장학", "학자금", "월세", "주거", "생활비", "일자리", "근로", "취업", "금융",
)
EXCLUDE_DOMAINS = (
    "전기차", "전기자동차", "전기이륜차", "수소차", "수소자동차", "이륜차",
    "어촌", "농업", "농가", "어업", "노인일자리", "어르신",
)
_QUERY_STOPWORDS = {
    "지원", "정책", "지원정책", "신청", "방법", "알려줘", "알려", "찾아줘", "찾아", "사업", "제도", "관련",
    "대한", "어떻게", "있어", "있을까", "받을", "있는", "해줘", "추천", "정보", "공고", "조건", "대상",
    "경기도", "에서", "하는",
}
_JOSA = re.compile(r"(에서|으로|에게|부터|까지|은|는|이|가|을|를|에|의|도|로|과|와)$")


def _fetch_all():
    key = get_key("GG_DATA_API_KEY") or "sample"
    rows, page = [], 1
    while page <= 3:
        r = guarded_get(
            config.GG_API_URL,
            timeout=config.GG_TIMEOUT * 2,
            params={"Key": key, "Type": "json", "pIndex": page, "pSize": 1000},
        ).json()
        if "RESULT" in r:
            code = gg_code(r["RESULT"].get("CODE"))
            if code == "200":
                break
            raise RuntimeError(f"{config.GG_CODE_MESSAGES.get(code, 'API 오류')} (코드 {code})")
        block = r.get("JobFndtnSportPolocy")
        if not block:
            break
        head = block[0]["head"]
        total = head[0]["list_total_count"]
        code = gg_code(head[1]["RESULT"]["CODE"])
        if code != "000":
            break
        got = block[1].get("row", []) if len(block) > 1 else []
        rows += got
        if len(rows) >= total or not got:
            break
        page += 1
    return rows


def _fmt(d):
    s = str(d or "").replace("-", "").strip()
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 else None


def _status(end):
    today = datetime.date.today().strftime("%Y%m%d")
    s = str(end or "").replace("-", "").strip()
    if len(s) != 8:
        return "상시/미표기"
    return "마감" if s < today else ("오늘 마감" if s == today else "모집 중")


def _extract_tokens(query: str) -> list[str]:
    tokens = []
    for raw in re.findall(r"[가-힣A-Za-z0-9]{2,}", query or ""):
        t = _JOSA.sub("", raw) if len(raw) >= 3 else raw
        if len(t) < 2 or t in _QUERY_STOPWORDS or cities_in(t):
            continue
        tokens.append(t)
    # 복합어 내 핵심 키워드(예: '한국장학재단' -> '장학', '학자금')도 보조 토큰으로 포함
    for kw in TARGET_KEYWORDS:
        if kw in (query or "") and kw not in tokens:
            tokens.append(kw)
    if "장학" in (query or "") and "학자금" not in tokens:
        tokens.append("학자금")
    return list(dict.fromkeys(tokens))


def is_excluded_domain(title: str, query: str = "") -> bool:
    """질의에 직접 언급되지 않은 비관련 분야(전기차·수소차·이륜차·어촌·농업 등) 공고 제외."""
    q = query or ""
    t = title or ""
    return any((d in t) and (d not in q) for d in EXCLUDE_DOMAINS)


def score_policy_relevance(title: str, inst: str, query: str = "", is_reg_match: bool = False) -> tuple[float, int, int]:
    """(거리점수, 질의일치수, 청년학생키워드일치수) 반환. 거리가 작을수록 관련도 높음."""
    hay = f"{title} {inst}"
    q_tokens = _extract_tokens(query)
    q_hits = sum(1 for tok in q_tokens if tok in hay)
    sy_hits = sum(1 for kw in TARGET_KEYWORDS if kw in hay)

    # 질의 핵심어 일치에 가장 큰 가중치 부여, 다음으로 대학생·청년 키워드 및 지역 일치 반영
    dist = 0.42
    dist -= min(0.20, q_hits * 0.12)
    dist -= min(0.14, sy_hits * 0.05)
    if is_reg_match:
        dist -= 0.08
    dist = round(max(0.05, min(0.45, dist)), 3)
    return dist, q_hits, sy_hits


@register
class GgJobPolicyProvider(SearchProvider):
    """경기도 일자리·청년 관련 지원정책 정보 API"""
    name = "gg_job_policy"
    kind = "support"

    def search(
        self,
        query: str = "",
        region: str = None,
        k: int = 6,
        refresh: bool = False,
        **filters,
    ) -> ProviderResponse:
        try:
            rows, note, _ = cached_json("gg_policy:all", CACHE_TTL, _fetch_all, force=refresh)
        except Exception as e:
            return ProviderResponse("error", self.name, f"경기도 지원정책 조회 실패: {e}")

        want_cities = cities_in(region) if region else cities_in(query)
        q_tokens = _extract_tokens(query)
        seen, candidates = set(), []
        for x in rows:
            title = (x.get("PBLANC_TITLE") or "").strip()
            if not title or title in seen:
                continue
            seen.add(title)
            if _status(x.get("RECRUT_END_DE")) == "마감":
                continue
            if is_excluded_domain(title, query):
                continue

            inst = (x.get("INST_NM") or "").strip()
            reg_nm = (x.get("REGION_NM") or "").strip()
            found_cities = cities_in(f"{reg_nm} {title} {inst}")
            if want_cities and found_cities and not (set(want_cities) & set(found_cities)):
                continue
            is_reg_match = bool(want_cities and (set(want_cities) & set(found_cities)))

            dist, q_hits, sy_hits = score_policy_relevance(title, inst, query=query, is_reg_match=is_reg_match)
            # 질의어가 있으면 질의어·대학생/청년 키워드·지역 중 하나도 맞지 않는 일반 공고는 제외
            if (q_tokens or query.strip()) and q_hits == 0 and sy_hits == 0 and not is_reg_match:
                continue

            end_raw = str(x.get("RECRUT_END_DE") or "99999999").replace("-", "").strip() or "99999999"
            candidates.append((
                dist,
                end_raw,
                SearchResult(
                    title=title,
                    source="gg_api",
                    provider=self.name,
                    url=x.get("DETAIL_PAGE_URL"),
                    fields={
                        "제공기관": inst or "경기도",
                        "구분": "지역" if is_reg_match else (x.get("DIV_NM") or "정책"),
                        "지역판정": ", ".join(found_cities) if found_cities else "경기도 공통",
                        "모집시작일": _fmt(x.get("RECRUT_BEGIN_DE")),
                        "모집종료일": _fmt(x.get("RECRUT_END_DE")),
                        "모집상태": _status(x.get("RECRUT_END_DE")),
                        "거리점수": dist,
                        "질의일치수": q_hits,
                        "청년키워드일치수": sy_hits,
                    },
                    missing=["지원금액 및 세부 자격조건은 API에 없음 → 상세 페이지 확인 필요"],
                    is_demo=False,
                ),
            ))

        candidates.sort(key=lambda item: (item[0], item[1]))
        out = [item[2] for item in candidates[:k]]
        msg = f"경기도 지원정책 {len(out)}건 조회" + (f" ({note})" if note else "")
        return ProviderResponse("ok" if out else "empty", self.name, msg, out)
