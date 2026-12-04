from langchain_ollama import ChatOllama
import config


def get_llm(temperature: float = 0.0, max_tokens: int = 512):
    """LLM은 이 함수 하나로만 만든다. keep_alive로 모델을 GPU에 상주시킨다."""
    return ChatOllama(
        model=config.LLM_MODEL,
        base_url=config.OLLAMA_BASE_URL,
        temperature=temperature,
        num_predict=max_tokens,
        keep_alive="60m",
    )


def warmup_llm():
    try:
        get_llm(max_tokens=8).invoke("안녕")
        return True
    except Exception as e:
        print("[llm] 워밍업 실패:", e)
        return False
