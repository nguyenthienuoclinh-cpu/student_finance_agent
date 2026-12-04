import json
import os
import time
import gradio as gr
import config
from agent import graph
from core import registry

SHARE_PUBLIC = os.environ.get("GRADIO_SHARE", "0") == "1"
SHOW_TRACE = True
SESSION_FILE = os.path.join(config.VECTORSTORE_DIR, "chat_session.json")

EXAMPLES = [
    "수입 40만원 지출 70만원 잔액 15만원 고정지출 30만원 14일 남았어 재무 상태 점검해줘",
    "경기도 월세 지원이랑 긴급 생활비 지원정책 알려줘",
    "수원에서 평일 저녁 주말 알바 찾아줘",
    "부족한 생활비 45만원 채울 수 있는 수원 알바 순위 매겨줘",
]

CUSTOM_CSS = """
.gradio-container { max-width: 1150px !important; margin: auto; }
.message, .prose, textarea { font-size: 16px !important; line-height: 1.6 !important; }
"""


def save_session(history, session, trace=""):
    os.makedirs(os.path.dirname(SESSION_FILE), exist_ok=True)
    with open(SESSION_FILE, "w", encoding="utf-8") as f:
        json.dump({"history": history, "session": session, "trace": trace}, f, ensure_ascii=False)


def load_session():
    if os.path.exists(SESSION_FILE):
        try:
            with open(SESSION_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            return d.get("history", []), d.get("session", {}), d.get("trace", "")
        except Exception:
            pass
    return [], {}, ""


def warmup_services():
    t = time.time()
    try:
        from rag import builder
        builder.warmup()
        rag_mode = builder.get_mode()
    except Exception as e:
        rag_mode = "확인 실패"
        print("[rag] 워밍업 실패:", type(e).__name__)
    print(f"RAG 워밍업 {time.time() - t:.1f}초 (문서 모드: {rag_mode})")

    from core.llm import warmup_llm
    t = time.time()
    llm_ok = warmup_llm()
    print(
        f"LLM 워밍업 {time.time() - t:.1f}초 "
        f"({'성공' if llm_ok else '실패 - Ollama 서버 확인'}) / 모델: {config.LLM_MODEL}"
    )
    return rag_mode, llm_ok


def respond(message, history, session):
    history = list(history or [])
    session = session if isinstance(session, dict) else {}
    message = (message or "").strip()
    if not message:
        return history, session, "", ""
    try:
        answer, state, session = graph.chat(message, session)
        trace = "\n".join(state.get("trace", []))
    except Exception as e:
        answer = f"처리 중 오류가 발생했어요. 잠시 후 다시 시도해 주세요. ({type(e).__name__})"
        trace = f"오류: {type(e).__name__}"
    history += [{"role": "user", "content": message}, {"role": "assistant", "content": answer}]
    trace_out = trace if SHOW_TRACE else ""
    save_session(history, session, trace_out)   # 매 턴마다 디스크에 자동 저장
    return history, session, "", trace_out


def reset():
    if os.path.exists(SESSION_FILE):
        os.remove(SESSION_FILE)                  # 새 상담 클릭 시 저장 파일 초기화
    return [], {}, "", ""


def create_app(rag_mode="seed"):
    with gr.Blocks(title="대학생 금융 위기 예방 에이전트", css=CUSTOM_CSS) as demo:
        gr.Markdown("## 🎓 대학생 금융 위기 예방·단기 일자리 매칭 에이전트")
        gr.Markdown(
            f"로컬 LLM(Ollama) `{config.LLM_MODEL}` · 지원정책(경기도 API + 문서 RAG) · 채용공고(잡아바 API)  \n"
            "💾 **세션 자동 저장 활성화됨**: 새로고침하거나 창을 다시 열어도 이전 대화가 복원됩니다. (초기화하려면 **[새 상담]** 클릭)"
        )
        if str(rag_mode).startswith("seed"):
            gr.Markdown("⚠️ 공식 문서가 없어 **샘플 초안 문서**로 답변합니다. 실제 신청 전 공식 안내를 확인하세요.")

        try:
            bot = gr.Chatbot(type="messages", height=620, label="상담")
        except TypeError:
            bot = gr.Chatbot(height=620, label="상담")

        session = gr.State({})

        box = gr.Textbox(
            lines=3,
            max_lines=6,
            placeholder="질문을 입력하세요. (Enter: 줄바꿈 / 전송: 아래 [보내기] 버튼 클릭)",
            show_label=False,
        )

        with gr.Row():
            send = gr.Button("보내기 (클릭하여 제출)", variant="primary", scale=3)
            clear = gr.Button("새 상담 (대화 초기화)", scale=1)

        with gr.Accordion("에이전트 실행 기록 (어떤 도구를 썼는지)", open=False):
            trace_box = gr.Textbox(show_label=False, lines=6, interactive=False)

        gr.Examples(EXAMPLES, inputs=box, label="박민수 하루 시나리오 예시 질문 (클릭 시 입력창에 채워짐)")

        # 페이지 로드/새로고침 시 저장된 대화와 상태 자동 복원
        demo.load(load_session, None, [bot, session, trace_box])

        send.click(respond, [box, bot, session], [bot, session, box, trace_box])
        clear.click(reset, None, [bot, session, box, trace_box])

    return demo


def launch(warmup=True):
    registry.clear()
    registry.autodiscover()
    try:
        gr.close_all()
    except Exception:
        pass

    rag_mode = "seed"
    if warmup:
        rag_mode, _ = warmup_services()

    demo = create_app(rag_mode=rag_mode)

    pw = os.environ.get("GRADIO_PASSWORD")
    try:
        from google.colab import userdata
        pw = userdata.get("GRADIO_PASSWORD") or pw
    except Exception:
        pass
    auth = ("demo", pw) if pw else None
    print("로그인:", "사용 (ID: demo)" if auth else "없음", "/ 공개 링크:", "켜짐" if SHARE_PUBLIC else "꺼짐")

    in_colab = False
    try:
        from google.colab import output
        output.set_iframe_height(0, True, max_height=1350)
        in_colab = True
    except Exception:
        pass

    launch_kwargs = {"share": SHARE_PUBLIC, "auth": auth, "debug": False}
    if in_colab:
        launch_kwargs.update({"inline": True, "height": 1300})

    demo.queue(max_size=8, default_concurrency_limit=1).launch(**launch_kwargs)
