from typing import TypedDict

VERSION = "v3"
INTENTS = ["finance", "finance_job", "support", "scholarship", "job", "general"]

FIELD_LABELS = {
    "monthly_income": "월수입",
    "monthly_expense": "월지출",
    "current_balance": "현재 잔액",
    "expected_fixed_cost": "고정지출(월세·통신비 등, 없으면 '없음')",
    "days_left": "다음 수입까지 남은 일수",
    "region": "희망 근무 지역(경기도 시·군, 예: 시흥)",
    "work_days": "근무 가능 요일(예: 평일, 주말, 월·수)",
    "work_time": "근무 가능 시간대(예: 저녁)",
    "job_keyword": "희망 직종(예: 카페, 물류)",
    "desired_hourly_wage": "희망 시급",
    "available_hours": "쓸 수 있는 총 근무 시간",
}
FINANCE_FIELDS = (
    "monthly_income",
    "monthly_expense",
    "current_balance",
    "expected_fixed_cost",
    "days_left",
)
SEARCH_FIELDS = (
    "region",
    "work_days",
    "work_time",
    "job_keyword",
    "desired_hourly_wage",
    "available_hours",
)
MONEY_FIELDS = (
    "monthly_income",
    "monthly_expense",
    "current_balance",
    "expected_fixed_cost",
    "desired_hourly_wage",
)

# 의도별 필수 정보. 이 값이 없으면 도구를 실행하지 않고 먼저 되묻는다(Human-in-the-loop).
REQUIRED = {
    "finance": ["monthly_income", "monthly_expense", "current_balance", "expected_fixed_cost"],
    "finance_job": ["monthly_income", "monthly_expense", "current_balance", "expected_fixed_cost"],
    "job": ["region", "work_days"],
    "support": [],
    "scholarship": [],
    "general": [],
}


class AgentState(TypedDict, total=False):
    user_input: str
    # 지속 상태 (세션 전체에 유지되는 재무 정보)
    finance_profile: dict    # monthly_income, monthly_expense, current_balance, expected_fixed_cost, days_left, risk_level, deficit
    # 호환용 통합 프로필 (현재 턴 검색 조건 + 재무 정보)
    profile: dict
    # 턴별 조회 상태 (매 새 질문 시작 시 초기화)
    turn_intent: str
    intent: str
    topic: str
    search_region: str | None
    search_job_type: str | None
    search_work_days: str | None
    search_work_time: str | None
    statewide: bool
    show_finance: bool       # 이번 턴에 금융 수치를 새로 입력했거나 재무 상태를 직접 물었을 때만 True
    pending_ask: bool
    missing: list
    ask: str                 # 되묻기 문구(있으면 도구를 실행하지 않고 사용자에게 전달)
    finance: dict            # calculate_finance 결과
    risk_level: str
    job_results: dict
    support_results: dict
    results: dict            # Tool별 결과(JSON 파싱본)
    answer: str
    trace: list              # 실행한 노드·Tool 기록(시연·디버깅용)
