from langchain_core.tools import tool
from core import registry
from core.regions import cities_in, nearby_cities
from tools.common import cache_policy, ensure_providers, dump

VERSION = "v3"
_RESTRICT = ("장애인", "경력", "자격증", "보훈", "외국인", "청소년", "여성", "면허")


def _format_items(responses):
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
    return items, provider_status


def _query_jobs(region=None, keyword=None, include_closed=False, k=5):
    with cache_policy():
        responses = registry.search_all(
            "jobs",
            "",
            region=region,
            keyword=keyword or None,
            include_closed=include_closed,
            k=k,
        )
    return _format_items(responses)


@tool
def search_jobs(region: str = "", keyword: str = "", include_closed: bool = False) -> str:
    """대학생을 위한 실제 단기 일자리(아르바이트) 채용공고를 잡아바 채용정보에서 검색한다.
    region은 경기도 시·군 이름(예: 시흥, 화성)이며 비우면 경기도 전체에서 시급이 확인된 공고를 우선 조회한다.
    keyword는 직종·업종 검색어(예: 카페, 물류), include_closed가 True면 마감된 공고도 포함한다.
    요청 지역·직종에 맞는 단기 알바 공고가 없으면 정규직을 섞지 않고 인접 시·군의 실제 알바 공고를 안내한다."""
    try:
        ensure_providers()
        region_note, use_region = None, None
        kw = (keyword or "").strip()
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

        items, provider_status = _query_jobs(use_region, kw, include_closed, k=5)

        fallback_notes = []
        keyword_fallback = None
        nearby_used = None

        # 1) 같은 지역에서 직종 키워드로 0건이면, 먼저 같은 지역 다른 단기 알바 확인
        if not items and kw:
            same_city_items, same_status = _query_jobs(use_region, "", include_closed, k=5)
            if same_city_items:
                items, provider_status = same_city_items, same_status
                keyword_fallback = kw
                fallback_notes.append(
                    f"{use_region or '경기도'}에서 '{kw}' 직종의 단기·아르바이트 공고는 0건이라 같은 지역의 다른 알바 공고를 보여드립니다."
                )

        # 2) 요청 지역에 실제 알바 공고가 0건(또는 직종 공고 0건)이면, 인접 경기도 시·군 순으로 확장
        if not items and use_region:
            neighbors = nearby_cities(use_region)
            # 2-a: 인접 도시 중 요청 직종(kw) 우선 검색
            if kw:
                for nb in neighbors:
                    nb_items, nb_status = _query_jobs(nb, kw, include_closed, k=5)
                    if nb_items:
                        items, provider_status = nb_items, nb_status
                        nearby_used = nb
                        fallback_notes.append(
                            f"{use_region}에 '{kw}' 단기·아르바이트 공고가 없어 인접 지역({nb})의 실제 알바 공고를 안내합니다."
                        )
                        break
            # 2-b: 인접 도시의 전체 단기·아르바이트 검색 (최대 5건까지 인접 순으로 수집)
            if not items:
                collected = []
                matched_cities = []
                seen_urls = set()
                for nb in neighbors:
                    nb_items, nb_status = _query_jobs(nb, "", include_closed, k=5)
                    for it in nb_items:
                        key = it.get("공고원문URL") or f"{it.get('업체명')}|{it.get('공고명')}"
                        if key not in seen_urls:
                            seen_urls.add(key)
                            collected.append(it)
                            if nb not in matched_cities:
                                matched_cities.append(nb)
                    if len(collected) >= 5:
                        break
                if collected:
                    items = collected[:5]
                    nearby_used = ", ".join(matched_cities)
                    if kw:
                        keyword_fallback = kw
                    kw_txt = f" '{kw}'" if kw else ""
                    fallback_notes.append(
                        f"{use_region}에는{kw_txt} 단기·아르바이트 공고가 0건(정규직·연봉제 제외)이어서, "
                        f"인접 경기도 지역({nearby_used})의 실제 단기·아르바이트 공고를 대신 안내합니다."
                    )

        if not items:
            ok = [p for p in provider_status if p["status"] != "error"]
            status = "empty" if ok else "error"
            msg = " / ".join(p["message"] for p in provider_status) or "조회 가능한 채용 데이터 소스가 없습니다."
        else:
            status = "ok"
            target_label = nearby_used or use_region or "경기도 전체"
            msg = f"{target_label} 단기·아르바이트 공고 {len(items)}건"
            if fallback_notes:
                msg = " ".join(fallback_notes) + f" ({msg})"

        if fallback_notes:
            region_note = " ".join(x for x in [region_note, *fallback_notes] if x)

        data = {
            "region": use_region,
            "nearby_region": nearby_used,
            "region_note": region_note,
            "keyword_fallback": keyword_fallback,
            "results": items,
            "provider_status": provider_status,
        }
        return dump(status, "jobaba_api", msg, data)
    except Exception as e:
        return dump("error", "jobaba_api", f"일자리 검색 중 오류: {e}", {"results": []})
