import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import api_guard, registry  # noqa: E402
from providers.jobs.jobaba_jobs import _is_parttime, parse_salary  # noqa: E402
from tools.match_jobs import match_jobs, rank_jobs  # noqa: E402
from tools.search_jobs import search_jobs  # noqa: E402
from tools.search_support import search_support  # noqa: E402


def main():
    registry.clear()
    registry.autodiscover()
    prev_cache = api_guard.is_cache_only()
    api_guard.set_cache_only(True)
    before = api_guard.calls_today()
    os.environ.pop("DEMO_REGION", None)

    results = []

    def check(name, cond, detail=""):
        ok = bool(cond)
        results.append(ok)
        print(("✅" if ok else "❌"), name, ("" if ok else f"→ {str(detail)[:300]}"))

    try:
        print("━━━ 1) 급여 범위 파싱 & 필요 근무시간 계산 ━━━")
        sal_range = parse_salary("시급 11000원 ~ 13000원")
        check(
            "시급 11000원 ~ 13000원 → min=11000, max=13000",
            sal_range["단위"] == "시급" and sal_range["시급최소"] == 11000 and sal_range["시급최대"] == 13000,
            sal_range,
        )
        ranked = rank_jobs(
            [{
                "업체명": "테스트카페",
                "공고명": "카페 단기 알바",
                "근무지역": "시흥시",
                "급여조건": "시급 11000원 ~ 13000원",
                "급여단위": sal_range["단위"],
                "시급최소": sal_range["시급최소"],
                "시급최대": sal_range["시급최대"],
                "모집마감일": "2026-12-31",
            }],
            deficit=350000,
            region="시흥",
        )
        check(
            "부족액 350,000원 / 최소시급 11,000원 → 약 32시간 (2732시간 아님)",
            ranked[0]["필요근무시간"] == "약 32시간" and "2732" not in ranked[0]["필요근무시간"],
            ranked[0]["필요근무시간"],
        )

        sal_bad_low = parse_salary("시급 500원")
        sal_bad_high = parse_salary("시급 200000원")
        sal_daily = parse_salary("일급 130000원")
        sal_annual = parse_salary("연봉 3000만원 ~ 5000만원")
        check("유효 범위(8,000~100,000) 밖 시급은 계산 제외", sal_bad_low["시급최소"] is None and sal_bad_high["시급최소"] is None, (sal_bad_low, sal_bad_high))
        check("일급은 시급으로 임의 환산하지 않음", sal_daily["단위"] == "일급" and sal_daily["일급최소"] == 130000 and sal_daily["시급최소"] is None, sal_daily)
        check("연봉은 시급 계산 제외", sal_annual["단위"] == "연봉" and sal_annual["시급최소"] is None, sal_annual)

        print("\n━━━ 2) 정규직/연봉제 필터링 검증 ━━━")
        check(
            "기간의 정함이 없는 근로계약 제외",
            not _is_parttime({
                "PBANC_CONT": "단기 생산직 채용",
                "PBANC_FORM_DIV": "기간의 정함이 없는 근로계약/ 파견근로 비희망",
                "PBANC_FORM_CD_NM": "01",
                "SALARY_COND": "월급 300만원",
            }),
        )
        check(
            "연봉 3000만원 공고 제외",
            not _is_parttime({
                "PBANC_CONT": "알바몬 기업 TM영업 관리 채용",
                "PBANC_FORM_DIV": "정규직",
                "PBANC_FORM_CD_NM": "01",
                "SALARY_COND": "연봉 3000만원 ~ 5000만원",
            }),
        )
        check(
            "정규직 + 아르바이트 문구 없는 01 코드 제외",
            not _is_parttime({
                "PBANC_CONT": "단순 사무원 모집",
                "PBANC_FORM_DIV": "정규직",
                "PBANC_FORM_CD_NM": "01",
                "SALARY_COND": "시급 11000원",
            }),
        )
        check(
            "실제 아르바이트(04) 통과",
            _is_parttime({
                "PBANC_CONT": "물류 보조 알바 모집",
                "PBANC_FORM_DIV": "아르바이트",
                "PBANC_FORM_CD_NM": "04",
                "SALARY_COND": "시급 13000원",
            }),
        )
        check(
            "시간(선택)제 계약직 + 시급 통과",
            _is_parttime({
                "PBANC_CONT": "단기 사무 보조",
                "PBANC_FORM_DIV": "기간의 정함이 있는 근로계약(시간(선택)제)2 개월",
                "PBANC_FORM_CD_NM": "02",
                "SALARY_COND": "시급 11000원",
            }),
        )

        print("\n━━━ 3) search_support 관련도 및 도메인 제외 검증 ━━━")
        sup_sch = json.loads(search_support.invoke({"query": "한국장학재단에서 지원하는 사업 있어?"}))
        gg_titles = [x["정책명"] for x in sup_sch["data"].get("gg_api", [])]
        print("  한국장학재단 질의 GG API:", gg_titles)
        bad_domains = ("전기차", "전기자동차", "전기이륜차", "수소차", "수소자동차", "어촌", "농업")
        check(
            "장학/지원 질의 시 전기차·수소차·어촌 공고 제외",
            not any(any(b in t for b in bad_domains) for t in gg_titles),
            gg_titles,
        )
        rag_docs = sup_sch["data"].get("rag", [])
        check(
            "RAG 샘플 문서에 샘플초안 상태 표시",
            bool(rag_docs) and all(r.get("시연용·샘플") and r.get("문서상태") == "샘플초안" for r in rag_docs),
            rag_docs,
        )

        sup_risk = json.loads(search_support.invoke({"query": "월세 지원", "region": "용인", "risk_level": "위험"}))
        check("위험 구간 시 불법 사금융 주의 문구 포함", bool(sup_risk["data"].get("safety_notice")))

        print("\n━━━ 4) search_jobs & 인접 지역 확장 검증 ━━━")
        jobs_sh = json.loads(search_jobs.invoke({"region": "시흥", "keyword": "카페"}))
        check("시흥 카페 조회 시 정규직/연봉제 미포함", jobs_sh["status"] in ("ok", "empty"))
        for item in jobs_sh["data"].get("results", []):
            check(
                f"공고 '{item['공고명'][:20]}' 연봉/정규직 아님",
                "연봉" not in str(item.get("급여조건") or "") and "기간의 정함이 없는" not in str(item.get("공고형태") or ""),
                item,
            )

        jobs_sn = json.loads(search_jobs.invoke({"region": "성남", "keyword": "카페"}))
        check(
            "성남 카페 0건 시 인접 지역 또는 같은 지역 실제 알바 안내",
            jobs_sn["status"] == "ok" and bool(jobs_sn["data"].get("results")),
            jobs_sn,
        )

        jobs_seoul = json.loads(search_jobs.invoke({"region": "서울"}))
        check("경기도 외 지역(서울)은 empty 반환", jobs_seoul["status"] == "empty", jobs_seoul)

        print("\n━━━ 5) match_jobs 입력 검증 ━━━")
        m_neg = json.loads(match_jobs.invoke({"deficit_amount": -5}))
        check("음수 부족액 오류 반환", m_neg["status"] == "error", m_neg)
        m_bad = json.loads(match_jobs.invoke({"deficit_amount": 200000, "jobs_json": "이건 JSON이 아님"}))
        check("깨진 JSON 오류 반환", m_bad["status"] == "error", m_bad)

        print(f"\n통과 {sum(results)}/{len(results)}  |  API 호출 횟수: {api_guard.calls_today() - before}회 (0이어야 정상)")
        assert all(results), f"{len(results) - sum(results)}건 실패"
    finally:
        api_guard.set_cache_only(prev_cache)


if __name__ == "__main__":
    main()
