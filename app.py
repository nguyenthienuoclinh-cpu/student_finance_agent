import argparse
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from ui.gradio_app import launch  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="대학생 금융 위기 예방·단기 일자리 매칭 에이전트 실행")
    parser.add_argument("--no-warmup", action="store_true", help="시작 시 RAG/LLM 워밍업을 건너뜁니다.")
    args = parser.parse_args()
    launch(warmup=not args.no_warmup)


if __name__ == "__main__":
    main()
