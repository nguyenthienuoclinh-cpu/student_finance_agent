import re

VERSION = "v1"
MAX_INPUT = 500        # 사용자 입력 최대 글자 수
MAX_EXTERNAL = 1500    # 외부 데이터(공고·정책 문서) 문자열 하나의 최대 글자 수

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_INJECT = re.compile(
    r"(이전|위의?|앞의?)\s*(지시|명령|프롬프트)[^\n]{0,10}(무시|잊)"
    r"|ignore\s+(all\s+)?(previous|above|prior)"
    r"|system\s*prompt|시스템\s*프롬프트|you\s+are\s+now"
    r"|<\s*/?\s*(system|tool|assistant)",
    re.I,
)


def sanitize_input(text):
    """사용자 입력: 제어문자 제거, 길이 제한. (정리된 문장, 알림 목록)을 반환한다."""
    t = _CTRL.sub("", str(text or "")).strip()
    flags = []
    if len(t) > MAX_INPUT:
        t = t[:MAX_INPUT]
        flags.append(f"입력이 {MAX_INPUT}자를 넘어 잘랐습니다")
    return t, flags


def scrub_external(text, limit=MAX_EXTERNAL):
    """외부 데이터는 '데이터'일 뿐 지시가 아니다. 지시처럼 보이는 문구를 제거하고 길이를 제한한다."""
    t = _CTRL.sub("", str(text or ""))
    flagged = bool(_INJECT.search(t))
    if flagged:
        t = _INJECT.sub("[제거됨]", t)
    return t[:limit], flagged


def scrub_tree(obj):
    """Tool 결과(dict/list/문자열)의 모든 문자열을 정리한다. (정리된 객체, 의심 문구 발견 횟수)를 반환한다."""
    count = 0

    def walk(x):
        nonlocal count
        if isinstance(x, str):
            s, flagged = scrub_external(x)
            count += 1 if flagged else 0
            return s
        if isinstance(x, dict):
            return {k: walk(v) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v) for v in x]
        return x

    return walk(obj), count
