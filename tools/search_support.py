import re
from langchain_core.tools import tool
from core import registry
from core.regions import cities_in
from providers.support.gg_job_policy import TARGET_KEYWORDS, is_excluded_domain
from tools.common import cache_policy, ensure_providers, dump

VERSION = "v3"
SCORE_THRESHOLD = 0.31      # 거리점수 기준(작을수록 관련)
STRONG_SCORE = 0.24         # 이하면 관련도 '높음'
STOPWORDS = {
    "지원", "정책", "지원정책", "신청", "방법", "알려줘", "알려", "찾아줘", "찾아", "사업", "제도", "관련",
    "대한", "어떻게", "있어", "있을까", "받을", "있는", "해줘", "추천", "정보", "공고", "조건", "대상",
    "경기도", "에서", "하는",
}
_JOSA = re.compile(r"(에서|으로|에게|부터|까지|은|는|이|가|을|를|에|의|도|로|과|와)$")
SAFETY_NOTICE = (
    "불법 사금융 주의: 문자·SNS 대출 광고, 수수료·보증금 선입금 요구, 신분증 사진·통장 사본·원격제어 앱 설치 요구는 "
    "사기를 의심하세요. 급할수록 정부·공공기관의 지원 제도를 먼저 확인하고, 의심되면 금융감독원 등 공공기관에 상담하세요."
)


def keywords(text):
    """질의에서 핵심 단어를 뽑는다. (조사·일반어·지역명 제외 + 대학생·청년 복합어 보조 토큰)"""
    out = []
    for t in re.findall(r"[가-힣A-Za-z0-9]{2,}", text or ""):
        if len(t) >= 3:
            t = _JOSA.sub("", t)
        if len(t) < 2 or t in STOPWORDS or cities_in(t):
            continue
        out.append(t)
    for kw in TARGET_KEYWORDS:
        if kw in (text or "") and kw not in out:
            out.append(kw)
    if "장학" in (text or "") and "학자금" not in out:
        out.append("학자금")
    return list(dict.fromkeys(out))


@tool
def search_support(query: str, region: str = "", risk_level: str = "", need_type: str = "") -> str:
    """대학생·청년을 위한 금융 지원 정책을 검색한다. 장학금, 생활비 지원, 청년 월세, 긴급복지, 금융사기 예방, 근로 규정은
    문서(RAG)에서, 경기도 청년·학생·일자리 지원정책 목록과 모집 기간은 경기도 API에서 찾아 출처별로 나눠 돌려준다.
    query는 검색어, region은 경기도 시·군 이름(예: 수원, 용인), risk_level은 금융 위험 수준, need_type은 필요한 지원 유형이다."""
    try:
        ensure_providers()
        q = " ".join(x for x in (query, need_type) if x).strip()
        if not q and not region:
            return dump("error", "support", "검색어가 비어 있습니다.", {})
        region_arg, notes = None, []
        if region:
            if cities_in(region):
                region_arg = region
            else:
                notes.append(f"'{region}'은(는) 경기도 31개 시·군에 없는 지역이라 지역 조건 없이 검색했습니다.")
        with cache_policy():
            responses = registry.search_all("support", q, region=region_arg, k=12)

        kws = keywords(q)
        rag, gg, provider_status, dropped = [], [], [], 0
        for resp in responses:
            provider_status.append({"provider": resp.provider, "status": resp.status, "message": resp.message})
            for r in resp.results:
                f = r.fields
                if r.source == "rag":
                    rag.append({
                        "정책명": r.title,
                        "출처기관": f.get("출처기관"),
                        "분류": f.get("분류"),
                        "내용": (f.get("내용") or "")[:300],
                        "문서상태": f.get("문서상태"),
                        "시연용·샘플": r.is_demo,
                        "공식URL": r.url,
                        "확인필요": r.missing,
                    })
                elif r.source == "gg_api":
                    if is_excluded_domain(r.title, q):
                        dropped += 1
                        continue
                    score = f.get("거리점수")
                    has_kw = any(k in r.title for k in kws)
                    has_target = any(kw in r.title for kw in TARGET_KEYWORDS)
                    if f.get("구분") == "지역" and (has_kw or has_target):
                        label = "지역·대상 일치"
                    elif has_kw:
                        label = "키워드 일치"
                    elif score is not None and score <= SCORE_THRESHOLD and has_target:
                        label = "높음" if score <= STRONG_SCORE else "보통"
                    else:
                        dropped += 1
                        continue
                    gg.append({
                        "정책명": r.title,
                        "제공기관": f.get("제공기관"),
                        "구분": f.get("구분"),
                        "관련도": label,
                        "거리점수": score,
                        "모집시작일": f.get("모집시작일"),
                        "모집종료일": f.get("모집종료일"),
                        "모집상태": f.get("모집상태"),
                        "지역판정": f.get("지역판정"),
                        "상세페이지": r.url,
                        "확인필요": r.missing,
                    })
        rag, gg = rag[:4], gg[:6]
        data = {
            "rag": rag,
            "gg_api": gg,
            "provider_status": provider_status,
            "notes": notes,
            "gg_filter": (
                f"질의어({', '.join(kws) or '없음'})·청년/대학생 키워드 기반 필터링 및 비관련 분야(차량·어촌 등) 제외, "
                f"관련도 낮은 {dropped}건 제외"
            ),
        }
        if not gg and any(p["provider"] == "gg_job_policy" and p["status"] != "error" for p in provider_status):
            data["gg_note"] = "관련도 기준을 넘는 경기도 지원정책 공고가 없습니다. 정책 상세는 문서(RAG) 결과를 참고하세요."
        if "위험" in (risk_level or ""):
            data["safety_notice"] = SAFETY_NOTICE
        if not rag and not gg:
            status = "error" if all(p["status"] == "error" for p in provider_status) else "empty"
            msg = "검색 결과가 없습니다. " + " / ".join(p["message"] for p in provider_status)
        else:
            status, msg = "ok", f"문서(RAG) {len(rag)}건, 경기도 API {len(gg)}건 (출처별로 구분됨)"
        return dump(status, "support", msg, data)
    except Exception as e:
        return dump("error", "support", f"지원정책 검색 중 오류: {e}", {})
