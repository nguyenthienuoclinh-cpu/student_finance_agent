import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import api_guard, registry  # noqa: E402


def main():
    registry.clear()
    registry.autodiscover()
    api_guard.set_cache_only(False)
    before = api_guard.calls_today()

    for kind, q in [("support", "청년 지원 정책"), ("jobs", "")]:
        for resp in registry.search_all(kind, q, refresh=True):
            if resp.provider == "rag_policy":
                continue
            print(f"[{resp.provider}] {resp.status} - {resp.message}")

    print(
        f"\n이번 WARM 실제 API 호출: {api_guard.calls_today() - before}회 "
        f"/ 오늘 누적: {api_guard.calls_today()}회 (상한 {api_guard.DAILY_LIMIT})"
    )


if __name__ == "__main__":
    main()
