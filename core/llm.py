import time
import requests
from langchain_ollama import ChatOllama
import config

_FORCE_CPU = False


def check_ollama_alive(timeout: float = 2.0) -> tuple[bool, str]:
    """Ollama 서버 연결 상태와 대상 모델 설치 여부를 확인한다."""
    try:
        resp = requests.get(f"{config.OLLAMA_BASE_URL.rstrip('/')}/api/tags", timeout=timeout)
        if resp.status_code != 200:
            return False, f"Ollama API 응답 오류 (HTTP {resp.status_code})"
        models = {m.get("name", "") for m in resp.json().get("models", [])}
        if config.LLM_MODEL not in models and f"{config.LLM_MODEL}:latest" not in models:
            return False, f"모델 '{config.LLM_MODEL}'이 Ollama에 없습니다. `ollama pull {config.LLM_MODEL}`을 실행하세요."
        return True, "ok"
    except Exception as e:
        return False, f"Ollama 서버({config.OLLAMA_BASE_URL}) 연결 실패: {e}"


def get_llm(
    temperature: float | None = None,
    max_tokens: int = 512,
    num_ctx: int | None = None,
    num_gpu: int | None = None,
):
    """LLM은 이 함수 하나로만 만든다.
    - VRAM 4GB 환경을 위해 num_ctx(기본 2048)와 temperature=0.0을 고정한다.
    - Vulkan/GPU 크래시(0xc0000005) 감지 또는 LLM_NUM_GPU=0 설정 시 CPU 모드(num_gpu=0)로 동작한다.
    """
    temp = config.LLM_TEMPERATURE if temperature is None else temperature
    ctx = config.LLM_NUM_CTX if num_ctx is None else num_ctx
    gpu = 0 if _FORCE_CPU else (config.LLM_NUM_GPU if num_gpu is None else num_gpu)
    kwargs = {
        "model": config.LLM_MODEL,
        "base_url": config.OLLAMA_BASE_URL,
        "temperature": temp,
        "num_ctx": ctx,
        "num_predict": max_tokens,
        "keep_alive": "60m",
    }
    if gpu is not None:
        kwargs["num_gpu"] = gpu
    return ChatOllama(**kwargs)


def warmup_llm(retries: int = 2, delay: float = 1.5) -> bool:
    """Ollama 서버/모델 확인 후 경량 워밍업 호출을 수행한다. GPU 크래시 시 자동으로 CPU 폴백을 시도한다."""
    global _FORCE_CPU
    for attempt in range(retries + 1):
        alive, msg = check_ollama_alive()
        if alive:
            break
        print(f"[llm] 연결 확인 ({attempt + 1}/{retries + 1}): {msg}")
        if attempt < retries:
            time.sleep(delay)
    else:
        return False

    for attempt in range(retries + 1):
        try:
            get_llm(max_tokens=8).invoke("안녕")
            return True
        except Exception as e:
            err = str(e)
            print(f"[llm] 워밍업 실패 ({attempt + 1}/{retries + 1}): {err}")
            if not _FORCE_CPU and ("0xc0000005" in err or "status code: 500" in err or "llama-server" in err):
                print("[llm] GPU 백엔드 오류 감지 → CPU 모드(num_gpu=0)로 전환하여 재시도합니다.")
                _FORCE_CPU = True
                continue
            if attempt < retries:
                time.sleep(delay)
    return False
