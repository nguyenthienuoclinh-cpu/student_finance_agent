import datetime
import json
import math
from langchain_core.tools import tool
from core.regions import cities_in
from providers.jobs.jobaba_jobs import MIN_HOURLY_WAGE, MAX_HOURLY_WAGE
from tools.common import dump

VERSION = "v2"
# 가중치(합계 100). 팀에서 확정할 값이며 여기만 바꾸면 전체에 반영된다.
WEIGHTS = {"급여": 40, "근무시간": 25, "지역": 25, "접수기간": 10}
ALWAYS_UNKNOWN = ["근무 요일", "근무 시간대", "근무 기간", "수업 시간표 충돌 여부", "통학 거리(시·군 단위 비교만 가능)"]
CAVEAT = "필요 근무시간은 세전 최소 시급 기준 단순 계산이며 주휴수당·세금·4대보험은 반영하지 않았습니다. 근무 조건은 공고 원문에서 확인하세요."


def _date(s):
    try:
        return datetime.date.fromisoformat(s) if s else None
    except Exception:
        return None


def _load_jobs(jobs_json):
    data = json.loads(jobs_json)
    if isinstance(data, dict):
        data = data.get("data", data)
        if isinstance(data, dict):
            data = data.get("results", [])
    if not isinstance(data, list):
        raise ValueError("일자리 목록 형식이 올바르지 않습니다.")
    return data


def _valid_hourly(val):
    return isinstance(val, (int, float)) and not isinstance(val, bool) and MIN_HOURLY_WAGE <= val <= MAX_HOURLY_WAGE


def rank_jobs(jobs, deficit=0, region="", desired_hourly=0, available_hours=0, today=None):
    """일자리 적합도를 계산해 순위 목록을 반환한다. (Tool, LangGraph, UI 공통 사용)
    값이 없거나 유효 범위(8,000~100,000원)를 벗어난 급여는 임의로 추정하지 않고 평가에서 제외한다."""
    today = today or datetime.date.today()
    want = cities_in(region) if region else []
    wages = [j["시급최소"] for j in jobs if _valid_hourly(j.get("시급최소"))]
    max_wage = max(wages) if wages else None
    total_w = sum(WEIGHTS.values())
    ranked = []
    for j in jobs:
        ev, ex, why = {}, [], []
        lo = j.get("시급최소") if _valid_hourly(j.get("시급최소")) else None

        # 1) 급여 (유효 범위 내 시급으로 확인되는 경우만)
        if lo:
            if desired_hourly > 0:
                ev["급여"] = min(1.0, lo / desired_hourly)
                why.append(f"시급 {lo:,}원 (희망 {desired_hourly:,.0f}원의 {min(100, lo / desired_hourly * 100):.0f}%)")
            else:
                ev["급여"] = lo / max_wage
                why.append(f"시급 {lo:,}원 (후보 중 최고 시급 대비 {lo / max_wage * 100:.0f}%)")
        else:
            ex.append(f"급여: {j.get('급여조건') or '미표기'} → 급여 단위가 '{j.get('급여단위') or '미표기'}'이거나 유효 시급 범위 외라 비교 불가")

        # 2) 필요 근무시간 (유효 시급 + 부족 금액이 있을 때만, 최소 시급 기준 보수적 계산)
        required_hours = None
        if lo and deficit > 0:
            required_hours = math.ceil(deficit / lo)
            if available_hours > 0:
                ev["근무시간"] = 1.0 if required_hours <= available_hours else available_hours / required_hours
                why.append(
                    f"부족 {deficit:,.0f}원을 채우려면 최소 시급({lo:,}원) 기준 약 {required_hours}시간 필요 (가능 {available_hours:g}시간)"
                )
            else:
                ex.append(f"근무시간: 약 {required_hours}시간 필요하지만 가능한 근무 시간을 입력하지 않아 평가 제외")
        elif deficit <= 0:
            ex.append("근무시간: 부족 금액이 없어 계산하지 않음")
        else:
            ex.append("근무시간: 시급이 확인되지 않아 필요 시간 자동 계산 불가")

        # 3) 지역
        job_cities = cities_in(j.get("근무지역"))
        if want and job_cities:
            ev["지역"] = 1.0 if set(want) & set(job_cities) else 0.0
            why.append(f"근무지역 {j.get('근무지역')} ({'희망 지역 일치' if ev['지역'] else '희망 지역과 다름'})")
        elif not want:
            ex.append("지역: 희망 지역을 입력하지 않아 평가 제외")
        else:
            ex.append("지역: 근무지역 미표기")

        # 4) 접수기간
        end = _date(j.get("모집마감일"))
        if end is None:
            ex.append("접수기간: 마감일 미표기")
        elif end < today:
            ev["접수기간"] = 0.0
            why.append("이미 마감된 공고")
        elif end >= datetime.date(2030, 1, 1):
            ev["접수기간"] = 1.0
            why.append("마감일이 먼 미래(상시 모집 가능성, 원문 확인)")
        else:
            days = (end - today).days
            ev["접수기간"] = 0.3 if days == 0 else (0.6 if days <= 7 else 1.0)
            why.append(f"마감까지 {days}일" if days else "오늘 마감")

        earned = sum(WEIGHTS[k] * s for k, s in ev.items())
        evaluated_w = sum(WEIGHTS[k] for k in ev)
        ranked.append({
            "업체명": j.get("업체명"),
            "공고명": j.get("공고명"),
            "근무지역": j.get("근무지역"),
            "급여조건": j.get("급여조건"),
            "직종": j.get("직종"),
            "모집마감일": j.get("모집마감일"),
            "공고원문URL": j.get("공고원문URL"),
            "시연용": j.get("시연용", False),
            "필요근무시간": f"약 {required_hours}시간" if required_hours is not None else "계산 불가",
            "획득점수": round(earned, 1),
            "평가기준_적합도": round(earned / evaluated_w * 100, 1) if evaluated_w else None,
            "평가반영률": round(evaluated_w / total_w * 100),
            "추천근거": why,
            "평가제외_확인필요": ex + ALWAYS_UNKNOWN,
            "지원자격주의": j.get("지원자격주의"),
            "공고형태주의": j.get("공고형태주의"),
        })
    ranked.sort(key=lambda r: (-r["획득점수"], r["모집마감일"] or "9999"))
    for i, r in enumerate(ranked, 1):
        r["순위"] = i
    return ranked


@tool
def match_jobs(
    deficit_amount: float = 0,
    jobs_json: str = "",
    region: str = "",
    keyword: str = "",
    desired_hourly_wage: float = 0,
    available_hours: float = 0,
) -> str:
    """검색된 일자리가 사용자 조건에 얼마나 맞는지 점수로 평가해 추천 순위를 준다.
    deficit_amount는 부족한 금액(원), jobs_json은 search_jobs 결과 JSON(비우면 직접 검색), region은 희망 근무 지역(시·군),
    desired_hourly_wage는 희망 시급(원), available_hours는 부족 금액을 벌기 위해 쓸 수 있는 총 근무 가능 시간이다.
    시급(8,000~100,000원)이 확인되는 공고만 필요 근무시간을 계산하고, 공고에 없는 정보는 추정하지 않고 '확인 필요'로 표시한다."""
    try:
        if deficit_amount < 0 or desired_hourly_wage < 0 or available_hours < 0:
            return dump("error", "match", "부족 금액, 희망 시급, 가능 시간은 0 이상이어야 합니다.", {})
        notes = []
        if region and not cities_in(region):
            notes.append(f"'{region}'은(는) 경기도 31개 시·군에 없는 지역이라 지역 평가에서 제외했습니다.")
            region = ""
        if jobs_json and jobs_json.strip():
            jobs = _load_jobs(jobs_json)
        else:
            from tools.search_jobs import search_jobs
            out = json.loads(search_jobs.invoke({"region": region, "keyword": keyword}))
            if out["status"] != "ok":
                return dump(
                    out["status"],
                    "match",
                    "평가할 공고가 없습니다. " + out["message"],
                    {"ranking": [], "notes": notes},
                )
            jobs = out["data"].get("results", [])
        if not jobs:
            return dump("empty", "match", "평가할 공고가 없습니다.", {"ranking": [], "notes": notes})
        ranking = rank_jobs(jobs, deficit_amount, region, desired_hourly_wage, available_hours)
        data = {
            "기준": {
                "부족금액": deficit_amount,
                "희망지역": region or "미입력",
                "희망시급": desired_hourly_wage or "미입력",
                "가능근무시간": available_hours or "미입력",
            },
            "가중치": WEIGHTS,
            "ranking": ranking,
            "notes": notes,
            "caveat": CAVEAT,
        }
        return dump(
            "ok",
            "match",
            f"공고 {len(ranking)}건 평가 (1위: {ranking[0]['업체명']}, 획득점수 {ranking[0]['획득점수']}/100)",
            data,
        )
    except Exception as e:
        return dump("error", "match", f"일자리 매칭 중 오류: {e}", {"ranking": []})
