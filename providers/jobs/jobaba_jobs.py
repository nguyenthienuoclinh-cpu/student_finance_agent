import datetime
import re
from core.base import SearchProvider, SearchResult, ProviderResponse
from core.registry import register
from core.api_guard import guarded_get, cached_json, get_key, gg_code
from core.regions import cities_in
import config

VERSION = "v3"
URL = config.GG_JOBABA_API_URL
BASE_TERMS = ["아르바이트", "알바", "단기"]     # 기본 검색어: 호출 3회, 이후 6시간 캐시
CACHE_TTL = 6 * 3600
MAX_PAGES = 3

MIN_HOURLY_WAGE = 8_000
MAX_HOURLY_WAGE = 100_000

_UNITS = ("시급", "월급", "연봉", "일급", "주급")
_WAGE_RANGE_RE = re.compile(r"(\d[\d,]*)\s*원?(?:\s*[~\-]\s*(\d[\d,]*)\s*원?)?")
_PT_TITLE = re.compile(r"아르바이트|알바(?!이오)|단기(?!\s*계약)|파트타임|시간제|일용")
_PT_FORM_KEYWORDS = ("아르바이트", "알바", "시간제", "단시간", "파트타임", "일용", "시간(선택)제")
_FULLTIME_FORM_KEYWORDS = ("기간의 정함이 없는 근로계약", "기간의 정함이 없는", "정규직", "상용직")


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
    """급여 문자열에서 단위와 최소·최대 금액을 정밀 추출한다.
    - '시급'은 8,000원 ~ 100,000원 범위만 유효한 시급으로 인정한다.
    - '시급 11000원 ~ 13000원' -> min_wage=11000, max_wage=13000.
    - '일급'은 일급 금액만 기록하고 시급으로는 환산(추측)하지 않는다.
    """
    s = (s or "").strip()
    if not s:
        return {
            "단위": "미표기",
            "시급최소": None,
            "시급최대": None,
            "일급최소": None,
            "일급최대": None,
            "유효여부": False,
        }

    unit = next((u for u in _UNITS if s.startswith(u)), None)
    if unit is None:
        unit = next((u for u in _UNITS if u in s), None)

    if unit not in ("시급", "일급"):
        return {
            "단위": unit or "단위 불명",
            "시급최소": None,
            "시급최대": None,
            "일급최소": None,
            "일급최대": None,
            "유효여부": False,
        }

    rest = s[s.find(unit) + len(unit):]
    m = _WAGE_RANGE_RE.search(rest)
    if not m:
        return {
            "단위": unit,
            "시급최소": None,
            "시급최대": None,
            "일급최소": None,
            "일급최대": None,
            "유효여부": False,
        }

    raw_nums = []
    for grp in m.groups():
        if grp:
            val = int(grp.replace(",", ""))
            if val > 0:
                raw_nums.append(val)

    if unit == "시급":
        valid = [n for n in raw_nums if MIN_HOURLY_WAGE <= n <= MAX_HOURLY_WAGE]
        if not valid:
            return {
                "단위": "시급",
                "시급최소": None,
                "시급최대": None,
                "일급최소": None,
                "일급최대": None,
                "유효여부": False,
            }
        return {
            "단위": "시급",
            "시급최소": min(valid),
            "시급최대": max(valid),
            "일급최소": None,
            "일급최대": None,
            "유효여부": True,
        }

    # unit == "일급"
    valid_daily = [n for n in raw_nums if n >= MIN_HOURLY_WAGE]
    return {
        "단위": "일급",
        "시급최소": None,
        "시급최대": None,
        "일급최소": min(valid_daily) if valid_daily else None,
        "일급최대": max(valid_daily) if valid_daily else None,
        "유효여부": bool(valid_daily),
    }


def _is_parttime(x):
    """정규직·상용직·연봉제 공고를 절대 제외하고 실제 아르바이트·단기·시간제 공고만 선별한다."""
    form = (x.get("PBANC_FORM_DIV") or "").strip()
    form_cd = (x.get("PBANC_FORM_CD_NM") or "").strip()
    form_all = f"{form} {form_cd}".strip()
    sal = (x.get("SALARY_COND") or "").strip()
    title = (x.get("PBANC_CONT") or "").strip()

    # 연봉제는 무조건 제외
    if sal.startswith("연봉") or "연봉" in sal:
        return False

    has_pt_form = any(k in form_all for k in _PT_FORM_KEYWORDS)
    has_fulltime_form = any(k in form_all for k in _FULLTIME_FORM_KEYWORDS)

    # 정규직/기간의 정함이 없는 근로계약/상용직이며 시간제·단시간·아르바이트 표기가 없으면 절대 제외
    if has_fulltime_form and not has_pt_form:
        return False

    # 코드 '01'(정규직) 단독이며 시간제·아르바이트 표기가 없으면 제외
    if form_cd == "01" and not has_pt_form:
        return False

    # 명시적으로 아르바이트/시간제/파트타임/일용 고용형태인 경우 인정
    if has_pt_form:
        return True

    # 계약직 등 기타 형태는 급여가 시급/일급이면서 제목에 아르바이트·단기·시간제 등 명확한 표기가 있을 때만 인정
    sal_info = parse_salary(sal)
    if sal_info["단위"] in ("시급", "일급") and sal_info["유효여부"] and _PT_TITLE.search(title):
        return True

    return False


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

        rows = [x for x in rows if _is_parttime(x)]           # 정규직/연봉제 제외, 알바·단기 공고만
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
        else:
            rows = [x for x in rows if cities_in(x.get("WORK_REGION_CONT")) or "경기" in str(x.get("WORK_REGION_CONT") or "")]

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
            elif sal["단위"] == "시급" and not sal["유효여부"]:
                missing.append("시급 금액이 유효 범위(8,000~100,000원)를 벗어나 자동 계산 제외")
            elif sal["단위"] != "시급":
                missing.append(f"급여 단위가 '{sal['단위']}'라 시간당 금액 자동 계산 불가")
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
                        "일급최소": sal["일급최소"],
                        "일급최대": sal["일급최대"],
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
