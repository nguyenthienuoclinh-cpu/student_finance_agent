# Student Finance & Part-Time Job Agent (대학생 금융 위기 예방·단기 일자리 매칭 에이전트)

LangGraph + ReAct Agent + RAG (FAISS & `multilingual-e5-small`) + Gyeonggi-do Open API 기반의 대학생 금융 위기 진단·지원정책 안내·단기 일자리 매칭 프로젝트입니다.

## 📁 프로젝트 구조

```text
student_finance_agent/
├── app.py                     # 애플리케이션 진입점 (Gradio 실행)
├── config.py                  # 전역 설정 (모델, 경로, API URL/코드)
├── requirements.txt           # 패키지 목록
├── .env.example               # 환경변수 템플릿
├── core/                      # 공통 인프라 계층
│   ├── base.py                # SearchResult / ProviderResponse / SearchProvider 추상 클래스
│   ├── llm.py                 # Ollama ChatOllama 생성·워밍업
│   ├── registry.py            # @register 기반 Provider 자동 탐색/조회
│   ├── api_guard.py           # 일일 호출 상한(800회)·디스크 캐시·키 조회
│   ├── regions.py             # 경기도 31개 시·군 매칭 유틸
│   └── demo.py                # 캐시 기반 시연 지역 통계 유틸
├── rag/                       # 로컬 정책 문서 벡터 검색 계층
│   └── builder.py             # E5 임베딩 + FAISS 인덱스 빌드/캐싱/검색
├── providers/                 # 데이터 소스 Provider 플러그인
│   ├── support/
│   │   ├── rag_policy.py      # 로컬/Drive 정책 문서 RAG Provider
│   │   └── gg_job_policy.py   # 경기도 일자리 지원정책 API Provider
│   └── jobs/
│       └── jobaba_jobs.py     # 잡아바 채용정보 API Provider (정규직/연봉제 필터링 포함)
├── tools/                     # LangChain Tool 계층
│   ├── common.py              # 캐시 정책 컨텍스트·JSON 직렬화 헬퍼
│   ├── finance.py             # 월간 수지·예상 잔액·일일 가용액·4단계 위험도 계산
│   ├── search_support.py      # 지원정책 통합 검색 (RAG + 경기도 API + 관련도 필터)
│   ├── search_jobs.py         # 단기 알바 공고 검색 (키워드 0건 시 같은 지역 대체)
│   └── match_jobs.py          # 급여·근무시간·지역·접수기간 가중치 기반 공고 순위 매칭
├── agent/                     # LangGraph 에이전트 오케스트레이션
│   ├── state.py               # AgentState 및 의도별 필수 슬롯 정의
│   ├── safety.py              # 입력 길이/제어문자 정리 및 프롬프트 인젝션 정제
│   ├── parse.py               # 규칙 기반·순서 기반 금액 추출, 의도 분류, 되묻기 문구 생성
│   ├── nodes.py               # understand / ask / finance / auto_tools 노드 및 분기 함수
│   ├── react_agent.py         # 읽기 전용 3종 Tool 기반 ReAct Agent
│   ├── compose.py             # 섹션별 최종 답변 조립 (금융·답변·지원정책·일자리·주의/면책)
│   └── graph.py               # StateGraph 컴파일 및 chat() 세션 루프
├── ui/
│   └── gradio_app.py          # Gradio 챗봇 UI (세션 JSON 자동 저장/복원)
├── data/policy_docs/          # 기본 샘플 정책 문서 (6개)
├── vectorstore/               # FAISS 인덱스·API 캐시·세션 저장 경로
├── scripts/                   # 초기화 및 운영 스크립트
│   ├── init_seed_docs.py      # 샘플 정책 문서 생성
│   ├── setup_ollama.py        # Ollama 서버 확인 및 모델 다운로드
│   └── warm_cache.py          # API 캐시 사전 워밍업
└── tests/                     # 모듈별 검증 스크립트
    ├── test_parse.py
    ├── test_safety_and_nodes.py
    ├── test_providers_cached.py
    ├── test_tools.py
    ├── test_react_agent.py
    └── test_graph.py
```

## 🚀 설치 및 실행

### 1. 패키지 설치
```bash
pip install -r requirements.txt
```

### 2. 환경변수 설정
`.env.example`을 `.env`로 복사한 뒤 필요에 따라 API 키와 모델 설정을 입력합니다.
```bash
cp .env.example .env
```

### 3. Ollama 준비 (로컬 LLM)
[Ollama](https://ollama.com)를 설치한 뒤 모델(`qwen2.5:7b` 등)을 준비합니다.
```bash
python scripts/setup_ollama.py
```

### 4. API 캐시 워밍업 (선택)
기본 Tool 실행은 API 호출 0회(캐시 전용 모드)로 동작합니다. 사전에 캐시를 채우려면 아래를 실행하세요.
```bash
python scripts/warm_cache.py
```

### 5. Gradio 웹 UI 실행
```bash
python app.py
# 워밍업 없이 바로 화면만 띄우려면:
python app.py --no-warmup
```

## 🧪 테스트 실행
```bash
python tests/test_parse.py
python tests/test_safety_and_nodes.py
python tests/test_tools.py
python tests/test_react_agent.py
python tests/test_graph.py
```
