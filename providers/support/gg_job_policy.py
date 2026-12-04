import datetime
from core.base import SearchProvider, SearchResult, ProviderResponse
from core.registry import register
from core.api_guard import guarded_get, cached_json, get_key, gg_code
from core.regions import cities_in
import config

VERSION = "v1"
CACHE_TTL = 6 * 3600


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


@register
class GgJobPolicyProvider(SearchProvider):
    """경기도 일자리 관련 지원정책 정보 API"""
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
        seen, out = set(), []
        for x in rows:
            title = (x.get("PBLANC_TITLE") or "").strip()
            if not title or title in seen:
                continue
            seen.add(title)
            if _status(x.get("RECRUT_END_DE")) == "마감":
                continue
            inst = (x.get("INST_NM") or "").strip()
            reg_nm = (x.get("REGION_NM") or "").strip()
            found_cities = cities_in(f"{reg_nm} {title} {inst}")
            if want_cities and found_cities and not (set(want_cities) & set(found_cities)):
                continue
            is_reg_match = bool(want_cities and (set(want_cities) & set(found_cities)))
            out.append(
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
                        "거리점수": 0.25 if is_reg_match else 0.30,
                    },
                    missing=["지원금액 및 세부 자격조건은 API에 없음 → 상세 페이지 확인 필요"],
                    is_demo=False,
                )
            )
        msg = f"경기도 지원정책 {len(out[:k])}건 조회" + (f" ({note})" if note else "")
        return ProviderResponse("ok" if out else "empty", self.name, msg, out[:k])
