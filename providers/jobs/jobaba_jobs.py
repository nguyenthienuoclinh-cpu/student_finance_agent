import datetime
import re
from core.base import SearchProvider, SearchResult, ProviderResponse
from core.registry import register
from core.api_guard import guarded_get, cached_json, get_key, gg_code
from core.regions import cities_in
import config

VERSION = "v2.1"
URL = config.GG_JOBABA_API_URL
BASE_TERMS = ["아르바이트", "알바", "단기"]     # 기본 검색어: 호출 3회, 이후 6시간 캐시
CACHE_TTL = 6 * 3600
MAX_PAGES = 3
_UNITS = ("시급", "월급", "연봉", "일급", "주급")
_PT_TITLE = re.compile(r"아르바이트|알바(?!이오)|단기(?!계약)")   # '알바이오텍', '단기계약직'은 제외


def _fetch_term(term):
    """PBANC_CONT=검색어 로 서버에서 먼저 좁혀 받는다. (지역 파라미터는 서버가 무시함)"""
    key = get_key("GG_JOBABA_API_KEY", "GG_DATA_API_KEY") or "sample"
    rows, page = [], 1
    while page <= MAX_PAGES:
        r, last = None, None
        for _ in range(2):
            try:
                r = guarded_get(
                    URL,
                    timeout=config.GG_TIMEOUT * 2,
                    params={"Key": key, "Type": "json", "pIndex": page, "pSize": 1000, "PBANC_CONT": term},
                ).json()
                break
            except Exception as e:
                last = e
        if r is None:
            if rows:
                break
            raise RuntimeError(f"잡아바 API 연결 실패: {last}")
        if "RESULT" in r:
            code = gg_code(r["RESULT"].get("CODE"))
            if code == "200":
                break
            raise RuntimeError(
                f"{config.GG_CODE_MESSAGES.get(code, r['RESULT'].get('MESSAGE', '알 수 없는 오류'))} (코드 {code})"
            )
        block = r.get("GGJOBABARECRUSTM")
        if not block:
            raise RuntimeError("응답 형식이 예상과 다릅니다.")
        head = block[0]["head"]
        total = head[0]["list_total_count"]
        code = gg_code(head[1]["RESULT"]["CODE"])
        if code == "200":
            break
        if code != "000":
            raise RuntimeError(f"{config.GG_CODE_MESSAGES.get(code, '알 수 없는 오류')} (코드 {code})")
        got = block[1].get("row", []) if len(block) > 1 else []
        rows += got
        if len(rows) >= total or not got:
            break
        page += 1
    return rows


def parse_salary(s):
    """'시급 N원'만 시급으로 인정한다. 그 외 단위는 숫자를 해석하지 않는다."""
    s = (s or "").strip()
    if not s:
        return {"단위": "미표기", "시급최소": None, "시급최대": None}
    unit = next((u for u in _UNITS if s.startswith(u)), None)
    if unit != "시급":
        return {"단위": unit or "단위 불명", "시급최소": None, "시급최대": None}
    nums = [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", s)]
    nums = [n for n in nums if n > 0]
    return {"단위": "시급", "시급최소": min(nums) if nums else None, "시급최대": max(nums) if nums else None}


def _is_parttime(x):
    """정규직(기간의 정함이 없는 근로계약)·연봉제를 제외하고 실제 아르바이트·단기 공고만 선별한다."""
    form = (x.get("PBANC_FORM_DIV") or "")
    sal = (x.get("SALARY_COND") or "").strip()
    title = (x.get("PBANC_CONT") or "")
    # 명백한 정규직/연봉제 공고 제외
    if "기간의 정함이 없는" in form or sal.startswith("연봉"):
        return False
    if "아르바이트" in form or "시간제" in form or "일용" in form:
        return True
    return bool(_PT_TITLE.search(title))


def _fmt(d):
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}" if d and len(d) == 8 else None


def _status(end):
    today = datetime.date.today().strftime("%Y%m%d")
    if not end:
        return "종료일 미표기"
    if end < today:
        return "마감"
    if end == today:
        return "오늘 마감"
    if end >= "20300101":
        return "모집 중(종료일이 먼 미래 - 상시 모집 가능성, 공고에서 확인)"
    return "모집 중"


@register
class JobabaJobsProvider(SearchProvider):
    """경기도일자리재단 잡아바 채용정보 API (실제 채용공고)"""
    name = "jobaba_jobs"
    kind = "jobs"

    def search(
        self,
        query: str = "",
        region: str = None,
        keyword: str = None,
        k: int = 5,
        include_closed: bool = False,
        refresh: bool = False,
        **filters,
    ) -> ProviderResponse:
        regions = cities_in(region) if region else cities_in(query)
        terms = list(BASE_TERMS)
        kw = (keyword or "").strip()
        if kw and kw not in terms:
            terms.append(kw)                       # 직종 키워드는 추가 호출 1회 (이후 캐시)

        rows_all, notes, errors = [], [], []
        for t in terms:
            try:
                data, note, _ = cached_json(f"jobaba:{t}", CACHE_TTL, lambda t=t: _fetch_term(t), force=refresh)
                rows_all += data
                if note:
                    notes.append(note)
            except Exception as e:
                errors.append(f"'{t}': {e}")
        if not rows_all:
            return ProviderResponse("error", self.name, "채용 데이터를 가져오지 못했습니다: " + " / ".join(errors))

        seen, rows = set(), []                     # 검색어 간 중복 제거
        for x in rows_all:
            key = x.get("URL") or f"{x.get('ENTRPRS_NM')}|{x.get('PBANC_CONT')}"
            if key not in seen:
                seen.add(key)
                rows.append(x)
        fetched = len(rows)

        rows = [x for x in rows if _is_parttime(x)]           # 알바·단기 공고만
        not_pt = fetched - len(rows)
        if kw:
            rows = [
                x for x in rows
                if kw in " ".join(str(x.get(f) or "") for f in ("PBANC_CONT", "ENTRPRS_NM", "RECRUT_FIELD_NM"))
            ]
        closed = 0
        if not include_closed:
            kept = [x for x in rows if _status(x.get("RCPT_END_DE")) != "마감"]
            closed = len(rows) - len(kept)
            rows = kept
        if regions:
            rows = [x for x in rows if set(cities_in(x.get("WORK_REGION_CONT"))) & set(regions)]

        # 시급이 확인되는 공고 우선, 그다음 마감이 가까운 순
        rows.sort(
            key=lambda x: (parse_salary(x.get("SALARY_COND"))["시급최소"] is None, x.get("RCPT_END_DE") or "99999999")
        )
        rows = rows[:k]

        where = "/".join(regions) if regions else "경기도 전체"
        state = "마감 포함" if include_closed else "접수 중"
        if rows:
            msg = f"{where} {state} 단기·아르바이트 공고 {len(rows)}건 (검색어: {', '.join(terms)})"
        else:
            msg = (
                f"현재 {where}에서 {state}인 단기·아르바이트 공고를 찾지 못했습니다 "
                f"(조회 {fetched}건 중 알바 아님 {not_pt}건, 마감 {closed}건 제외). 다른 지역 공고는 섞지 않았습니다."
            )
        if errors:
            msg += " / 일부 검색어 조회 실패: " + " / ".join(errors)
        if notes:
            msg += " / " + notes[0]

        results = []
        for x in rows:
            sal = parse_salary(x.get("SALARY_COND"))
            missing = ["근무 시간·요일·기간은 API에 없음 → 공고 원문에서 확인"]
            if sal["단위"] == "미표기":
                missing.append("급여조건 미표기")
            elif sal["단위"] != "시급":
                missing.append(f"급여 단위가 '{sal['단위']}'라 시간당 금액 계산 불가")
            results.append(
                SearchResult(
                    title=x.get("PBANC_CONT") or "공고명 없음",
                    source="jobaba_api",
                    provider=self.name,
                    url=x.get("URL"),
                    fields={
                        "업체명": x.get("ENTRPRS_NM"),
                        "직종": x.get("RECRUT_FIELD_NM") or "확인 필요",
                        "근무지역": x.get("WORK_REGION_CONT") or "확인 필요",
                        "급여조건": x.get("SALARY_COND") or "확인 필요",
                        "급여단위": sal["단위"],
                        "시급최소": sal["시급최소"],
                        "시급최대": sal["시급최대"],
                        "근무시간": "확인 필요",
                        "근무요일": "확인 필요",
                        "근무기간": "확인 필요",
                        "공고형태": x.get("PBANC_FORM_DIV"),
                        "경력": x.get("CAREER_DIV"),
                        "학력": x.get("ACDMCR_DIV"),
                        "채용인원": x.get("EMPLMNT_PSNCNT"),
                        "모집시작일": _fmt(x.get("RCPT_BGNG_DE")),
                        "모집마감일": _fmt(x.get("RCPT_END_DE")),
                        "모집상태": _status(x.get("RCPT_END_DE")),
                    },
                    missing=missing,
                    is_demo=False,
                )
            )
        return ProviderResponse("ok" if results else "empty", self.name, msg, results)
