import os
import shutil
import subprocess
import sys
import time
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import config  # noqa: E402

OLLAMA_URL = config.OLLAMA_BASE_URL
MODELS_TO_PULL = list(dict.fromkeys(config.MODEL_CHOICES.values()))


def ollama_alive():
    try:
        return requests.get(OLLAMA_URL, timeout=2).status_code == 200
    except Exception:
        return False


def main():
    if shutil.which("ollama") is None:
        print("❌ ollama CLI를 찾을 수 없습니다. https://ollama.com 에서 설치한 뒤 다시 실행하세요.")
        sys.exit(1)

    if not ollama_alive():
        print("Ollama 서버 시작 시도 중...")
        subprocess.Popen(["ollama", "serve"], start_new_session=True)
        for _ in range(30):
            if ollama_alive():
                break
            time.sleep(1)

    if not ollama_alive():
        print(f"❌ Ollama 서버({OLLAMA_URL})에 연결할 수 없습니다.")
        sys.exit(1)
    print(f"✅ Ollama 서버 실행 중: {OLLAMA_URL}")

    installed = {m["name"] for m in requests.get(f"{OLLAMA_URL}/api/tags", timeout=5).json().get("models", [])}
    for m in MODELS_TO_PULL:
        if m in installed:
            print(f"↪ {m} 이미 있음")
        else:
            print(f"⬇ {m} 다운로드 중...")
            subprocess.run(["ollama", "pull", m], check=True)


if __name__ == "__main__":
    main()
