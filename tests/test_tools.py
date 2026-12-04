import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import api_guard, registry  # noqa: E402
from core.demo import get_demo_region, region_counts  # noqa: E402
from tools.match_jobs import match_jobs  # noqa: E402
from tools.search_jobs import search_jobs  # noqa: E402
from tools.search_support import search_support  # noqa: E402


def main():
    registry.clear()
    registry.autodiscover()
    before = api_guard.calls_today()
    os.environ.pop("DEMO_REGION", None)
    print("[접수 중 알바 공고 확인 지역]", region_counts()[0] or "없음", "/ 자동 선택:", get_demo_region()[0])

    def run_support(**kw):
        out = json.loads(search_support.invoke(kw))
        d = out["data"]
        print(f"\n▶ search_support {kw}\n  {out['status']} - {out['message']}")
        print("  RAG:", [x["정책명"][:14] for x in d.get("rag", [])])
        for x in d.get("gg_api", []):
            print(f"  경기도API [{x['관련도']}] {x['정책명'][:34]} ({x['거리점수']})")
        if d.get("gg_note"):
            print("  ℹ", d["gg_note"])
        if d.get("gg_filter"):
            print("  필터:", d["gg_filter"])
        if d.get("safety_notice"):
            print("  ⚠ 사금융 주의 문구 포함")

    def run_jobs(**kw):
        out = json.loads(search_jobs.invoke(kw))
        d = out["data"]
        print(f"\n▶ search_jobs {kw}\n  {out['status']} - {out['message']}")
        for x in d.get("results", []):
            print(f"   • {x['업체명']} | {x['공고명'][:26]} | {x['근무지역']} | {x['급여조건']} | 형태 {x.get('공고형태')} | 마감 {x['모집마감일']}")
            if x.get("공고형태주의"):
                print("       ⚠", x["공고형태주의"])
            if x.get("지원자격주의"):
                print("       ⚠", x["지원자격주의"])
        return out

    def run_match(**kw):
        out = json.loads(match_jobs.invoke(kw))
        d = out["data"]
        shown = {k: (v[:40] + "..." if isinstance(v, str) and len(v) > 40 else v) for k, v in kw.items()}
        print(f"\n▶ match_jobs {shown}\n  {out['status']} - {out['message']}")
        for n in d.get("notes", []):
            print("  notes:", n)
        for r in d.get("ranking", []):
            print(
                f"  {r['순위']}위 {r['업체명']} | {r['공고명'][:22]} | {r['급여조건']} | "
                f"필요 {r['필요근무시간']} | 획득 {r['획득점수']}/100 (평가반영 {r['평가반영률']}%, 기준적합도 {r['평가기준_적합도']}%)"
            )
            print("      근거:", r["추천근거"])
            print("      제외:", [e for e in r["평가제외_확인필요"] if e.split(":")[0] in ("급여", "근무시간", "지역", "접수기간")])
        return out

    print("\n━━━ search_support v2 ━━━")
    run_support(query="국가장학금 신청 방법")
    run_support(query="월세 지원", region="용인", risk_level="위험")
    run_support(query="청년 면접 지원")
    run_support(query="치킨 맛집")
    run_support(query="청년 지원", region="서울")
    run_support(query="")

    print("\n━━━ search_jobs v2.1 ━━━")
    jobs_out = run_jobs()
    run_jobs(region="시흥", keyword="카페")
    run_jobs(region="수원")
    run_jobs(region="서울")

    print("\n━━━ match_jobs v1 ━━━")
    run_match(deficit_amount=200000)
    run_match(deficit_amount=200000, region="시흥", desired_hourly_wage=12000, available_hours=20)
    run_match(deficit_amount=200000, jobs_json=json.dumps(jobs_out), region="시흥")
    run_match(deficit_amount=0, region="시흥")
    run_match(deficit_amount=200000, region="수원")
    run_match(deficit_amount=-5)
    run_match(deficit_amount=200000, jobs_json="이건 JSON이 아님")

    print(f"\nAPI 호출 횟수: {api_guard.calls_today() - before}회 (0이어야 정상)")


if __name__ == "__main__":
    main()
