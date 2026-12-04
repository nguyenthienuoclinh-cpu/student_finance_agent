import json
from langchain_core.tools import tool
from core import registry
from core.regions import cities_in
from tools.common import cache_policy, ensure_providers, dump

VERSION = "v2.1"
_RESTRICT = ("장애인", "경력", "자격증", "보훈", "외국인", "청소년", "여성", "면허")


@tool
def search_jobs(region: str = "", keyword: str = "", include_closed: bool = False) -> str:
    """대학생을 위한 실제 단기 일자리(아르바이트) 채용공고를 잡아바 채용정보에서 검색한다.
    region은 경기도 시·군 이름(예: 시흥, 화성)이며 비우면 경기도 전체에서 시급이 확인된 공고를 우선 조회한다.
    keyword는 직종·업종 검색어(예: 카페, 물류), include_closed가 True면 마감된 공고도 포함한다.
    근무 시간·요일은 API에 없어 '확인 필요'로 표시된다."""
    try:
        ensure_providers()
        region_note, use_region = None, None
        if region:
            found = cities_in(region)
            if not found:
                return dump(
                    "empty",
                    "jobaba_api",
                    f"'{region}'은(는) 경기도 31개 시·군에 없는 지역이라 조회하지 않았습니다. 다른 지역 공고는 섞지 않았습니다.",
                    {"results": []},
                )
            use_region = found[0]
        else:
            use_region = None
            region_note = "특정 시·군을 지정하지 않아 경기도 전체에서 시급이 확인된 단기·아르바이트 공고를 우선 조회했습니다."

        with cache_policy():
            responses = registry.search_all(
                "jobs",
                "",
                region=use_region,
                keyword=keyword or None,
                include_closed=include_closed,
                k=5,
            )
        items, provider_status = [], []
        for resp in responses:
            provider_status.append({"provider": resp.provider, "status": resp.status, "message": resp.message})
            for r in resp.results:
                f = dict(r.fields)
                caution = [w for w in _RESTRICT if w in r.title]
                form = (f.get("공고형태") or "").strip()
                form_note = (
                    f"공고형태가 '{form}'로 표기되어 있습니다(제목·형태 기준으로 알바 공고로 판정). 근무 형태는 공고 원문에서 확인"
                    if form and form != "아르바이트"
                    else None
                )
                items.append({
                    "공고명": r.title,
                    "공고원문URL": r.url,
                    "출처": "잡아바 채용정보 API(실제 공고)",
                    "시연용": r.is_demo,
                    **f,
                    "확인필요": r.missing,
                    "공고형태주의": form_note,
                    "지원자격주의": (
                        f"제목에 '{', '.join(caution)}' 표기가 있어 지원 자격 제한 가능성, 공고 원문에서 확인"
                        if caution
                        else None
                    ),
                })
        if not items and keyword:
            alt = json.loads(
                search_jobs.invoke(
                    {"region": use_region or "", "keyword": "", "include_closed": include_closed}
                )
            )
            if alt.get("status") == "ok":
                fb = f"직종 '{keyword}'에 맞는 공고는 없어 같은 지역의 다른 알바 공고를 보여드립니다."
                alt["message"] = fb + " " + alt["message"]
                alt["data"]["region_note"] = ((alt["data"].get("region_note") or "") + " " + fb).strip()
                alt["data"]["keyword_fallback"] = keyword
                return json.dumps(alt, ensure_ascii=False)
        if not items:
            ok = [p for p in provider_status if p["status"] != "error"]
            status = "empty" if ok else "error"
            msg = " / ".join(p["message"] for p in provider_status) or "조회 가능한 채용 데이터 소스가 없습니다."
        else:
            status, msg = "ok", f"{use_region or '경기도 전체'} 공고 {len(items)}건"
        data = {
            "region": use_region,
            "region_note": region_note,
            "results": items,
            "provider_status": provider_status,
        }
        return dump(status, "jobaba_api", msg, data)
    except Exception as e:
        return dump("error", "jobaba_api", f"일자리 검색 중 오류: {e}", {"results": []})
