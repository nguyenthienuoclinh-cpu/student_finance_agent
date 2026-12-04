import json
import os
from contextlib import contextmanager
from core import api_guard, registry


@contextmanager
def cache_policy():
    """기본은 캐시 전용(API 호출 0회). 환경변수 TOOL_ALLOW_LIVE=1 이면 호출을 허용한다."""
    prev = api_guard.is_cache_only()
    if os.environ.get("TOOL_ALLOW_LIVE") != "1":
        api_guard.set_cache_only(True)
    try:
        yield
    finally:
        api_guard.set_cache_only(prev)


def ensure_providers():
    if not registry.list_providers():
        registry.autodiscover()


def dump(status, source, message, data):
    return json.dumps(
        {"status": status, "source": source, "message": message, "data": data},
        ensure_ascii=False,
    )
