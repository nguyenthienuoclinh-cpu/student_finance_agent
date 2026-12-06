import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = os.environ.get("APP_BASE_DIR", os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
POLICY_DOCS_DIR = os.path.join(DATA_DIR, "policy_docs")
VECTORSTORE_DIR = os.path.join(BASE_DIR, "vectorstore")

# --- LLM (Local Ollama) ---
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
MODEL_CHOICES = {
    "qwen2.5:3b": "qwen2.5:3b",
    "qwen3b": "qwen2.5:3b",
    "qwen": "qwen2.5:7b",
    "exaone": "exaone3.5:7.8b",
}
ACTIVE_MODEL = os.environ.get("ACTIVE_MODEL", "qwen2.5:3b")
LLM_MODEL = MODEL_CHOICES.get(ACTIVE_MODEL, ACTIVE_MODEL)
LLM_NUM_CTX = int(os.environ.get("LLM_NUM_CTX", "2048"))
LLM_TEMPERATURE = float(os.environ.get("LLM_TEMPERATURE", "0.0"))
_raw_num_gpu = os.environ.get("LLM_NUM_GPU", "").strip()
LLM_NUM_GPU = int(_raw_num_gpu) if _raw_num_gpu else None

# --- Embeddings (Local HuggingFace) ---
EMBED_MODEL = os.environ.get("EMBED_MODEL", "intfloat/multilingual-e5-small")

# --- Gyeonggi Data Platform API ---
GG_API_URL = "https://openapi.gg.go.kr/JobFndtnSportPolocy"
GG_JOBABA_API_URL = "https://openapi.gg.go.kr/GGJOBABARECRUSTM"
GG_DEFAULT_PSIZE = 100
GG_MAX_PSIZE = 1000
GG_TIMEOUT = 10
GG_RETRY = 3

GG_CODE_MESSAGES = {
    "000": "정상 처리",
    "200": "해당 조건의 데이터가 없습니다.",
    "290": "인증키 오류입니다. GG_DATA_API_KEY를 확인하세요.",
    "300": "필수 요청값이 누락되었습니다.",
    "310": "해당 서비스를 찾을 수 없습니다.",
    "333": "요청 위치(페이지) 값이 올바르지 않습니다.",
    "336": "한 번에 1,000건을 초과해 요청했습니다.",
    "337": "일일 트래픽 제한을 초과했습니다.",
    "500": "서버 오류입니다. 잠시 후 다시 시도하세요.",
    "600": "데이터베이스 연결 오류입니다.",
    "601": "SQL 문장 오류입니다.",
}


def get_gg_key() -> str:
    """Return Gyeonggi Data API key from environment (defaults to 'sample')."""
    return os.environ.get("GG_DATA_API_KEY", "sample")
