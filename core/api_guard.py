import datetime
import hashlib
import json
import os
import time
import requests
import config

COUNT_FILE = os.path.join(config.VECTORSTORE_DIR, "api_calls.json")
CACHE_DIR = os.path.join(config.VECTORSTORE_DIR, "api_cache")
DAILY_LIMIT = 800          # 실제 한도 1,000회보다 낮게 잡아 여유를 둔다


def _today():
    return str(datetime.date.today())


def _load_count():
    try:
        with open(COUNT_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("date") == _today():
            return d
    except Exception:
        pass
    return {"date": _today(), "count": 0}


def calls_today():
    return _load_count()["count"]


def set_cache_only(flag):
    """True면 API를 절대 호출하지 않고 저장된 캐시만 사용한다. (테스트용)"""
    os.environ["API_CACHE_ONLY"] = "1" if flag else "0"


def is_cache_only():
    return os.environ.get("API_CACHE_ONLY") == "1"


def guarded_get(url, **kwargs):
    """프로젝트의 모든 외부 API 호출은 이 함수 하나만 거친다."""
    if is_cache_only():
        raise RuntimeError("캐시 전용 모드: API를 호출하지 않습니다.")
    d = _load_count()
    if d["count"] >= DAILY_LIMIT:
        raise RuntimeError(f"오늘 API 호출 상한({DAILY_LIMIT}회)에 도달해 호출을 중단했습니다.")
    d["count"] += 1
    os.makedirs(os.path.dirname(COUNT_FILE), exist_ok=True)
    with open(COUNT_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f)
    return requests.get(url, **kwargs)


def _path(key):
    return os.path.join(CACHE_DIR, f"{hashlib.sha1(key.encode()).hexdigest()[:12]}.json")


def cached_json(key, ttl, fetch, force=False):
    """디스크 캐시. 반환: (데이터, 안내문 또는 None, 캐시에서 읽었는지)
    - 캐시가 신선하면 API를 호출하지 않는다.
    - 호출이 실패하면 오래된 캐시라도 사용하고 안내문을 돌려준다.
    """
    path, saved = _path(key), None
    try:
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
    except Exception:
        saved = None
    age = (time.time() - saved["t"]) if saved else None

    if saved and (is_cache_only() or (not force and age < ttl)):
        return saved["data"], None, True
    if is_cache_only():
        raise RuntimeError("저장된 캐시가 없습니다. warm_cache 스크립트를 먼저 실행하세요.")
    try:
        data = fetch()
    except Exception as e:
        if saved:
            return saved["data"], f"최신 조회 실패로 {int(age // 60)}분 전 저장 데이터를 사용했습니다: {e}", True
        raise
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"t": time.time(), "key": key, "data": data}, f, ensure_ascii=False)
    return data, None, False


def get_key(*names):
    """환경변수 → Colab Secrets 순으로 인증키를 찾는다. 키 값은 출력하지 않는다."""
    for n in names:
        v = os.environ.get(n)
        if v and v.strip():
            return v.strip()
        try:
            from google.colab import userdata
            v = userdata.get(n)
            if v and v.strip():
                return v.strip()
        except Exception:
            pass
    return None


def gg_code(code):
    """'INFO-000' → '000', 'ERROR-290' → '290'"""
    return str(code).split("-")[-1]
