import json
import os
from core import api_guard
from core.regions import cities_in

VERSION = "v1"


def _read_cache(term):
    """채용 캐시 파일을 직접 읽는다. API는 호출하지 않는다."""
    try:
        with open(api_guard._path(f"jobaba:{term}"), encoding="utf-8") as f:
            return json.load(f)["data"]
    except Exception:
        return []


def region_counts():
    """캐시에서 접수 중인 알바 공고를 시·군별로 센다. (쉼표로 묶인 지역은 분리해서 각각 계산)"""
    from providers.jobs import jobaba_jobs as jj
    seen, rows = set(), []
    for t in jj.BASE_TERMS:
        for x in _read_cache(t):
            key = x.get("URL") or f"{x.get('ENTRPRS_NM')}|{x.get('PBANC_CONT')}"
            if key not in seen:
                seen.add(key)
                rows.append(x)
    counts, hourly = {}, {}
    for x in rows:
        if not jj._is_parttime(x) or jj._status(x.get("RCPT_END_DE")) == "마감":
            continue
        has_hourly = jj.parse_salary(x.get("SALARY_COND"))["시급최소"] is not None
        for c in set(cities_in(x.get("WORK_REGION_CONT"))):
            counts[c] = counts.get(c, 0) + 1
            hourly[c] = hourly.get(c, 0) + (1 if has_hourly else 0)
    return counts, hourly


def get_demo_region():
    """(지역 또는 None, 선택 근거 문구). 환경변수 DEMO_REGION이 있으면 그 값으로 고정한다."""
    fixed = (os.environ.get("DEMO_REGION") or "").strip()
    if fixed:
        found = cities_in(fixed)
        if found:
            return found[0], f"설정(DEMO_REGION)으로 고정한 지역: {found[0]}"
    counts, hourly = region_counts()
    if not counts:
        return None, "저장된 데이터에서 접수 중인 알바 공고가 확인된 경기도 지역이 없습니다."
    best = sorted(counts, key=lambda c: (-counts[c], -hourly.get(c, 0), c))[0]
    return best, f"저장된 데이터에서 접수 중 알바 공고가 가장 많이 확인된 지역: {best}({counts[best]}건)"
