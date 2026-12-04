import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import api_guard, registry  # noqa: E402


def main():
    registry.clear()
    registry.autodiscover()
    prev = api_guard.is_cache_only()
    api_guard.set_cache_only(True)
    before = api_guard.calls_today()
    print("등록된 Provider:", registry.list_providers())

    def show(kind, provider, q, **kw):
        t = time.time()
        print(f"\n🔎 [{kind}] {q!r} {kw if kw else ''}")
        for resp in registry.search_all(kind, q, **kw):
            if resp.provider != provider:
                continue
            print(f"  {resp.status} - {resp.message}  ({time.time() - t:.1f}초)")
            for r in resp.results:
                f = r.fields
                if kind == "support":
                    print(f"   • [{f['구분']}] {r.title[:36]} | {f['제공기관']} | {f['모집상태']}")
                else:
                    print(f"   • {f['업체명']} | {r.title[:30]} | {f['근무지역']} | {f['급여조건']}({f['급여단위']}) | 마감 {f['모집마감일']}")
                print(f"       {r.url}")
                if r.missing:
                    print(f"       ⚠ {r.missing}")

    try:
        show("support", "gg_job_policy", "수원에 일자리 지원 정책 알려줘")
        show("support", "gg_job_policy", "용인 청년 지원")
        show("jobs", "jobaba_jobs", "수원에서 알바 찾아줘")
        show("jobs", "jobaba_jobs", "성남 단기 아르바이트")
        show("jobs", "jobaba_jobs", "화성 알바")
        show("jobs", "jobaba_jobs", "경기도 알바 전체")
        show("jobs", "jobaba_jobs", "의정부 알바", include_closed=True)
        print(f"\nAPI 호출 횟수: {api_guard.calls_today() - before}회 (0이어야 정상)")
    finally:
        api_guard.set_cache_only(prev)


if __name__ == "__main__":
    main()
