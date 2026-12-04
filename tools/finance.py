import json
from langchain_core.tools import tool


def calculate_finance(
    monthly_income,
    monthly_expense,
    current_balance,
    expected_fixed_cost=0,
    days_left=None,
):
    """대학생 금융 위기 수준을 정밀 계산한다.
    - monthly_expense: 변동 생활비(식비·교통비 등) 또는 총지출
    - expected_fixed_cost: 아직 납부 전인 고정지출(월세·공과금 등)
    """
    monthly_gap = monthly_income - (monthly_expense + expected_fixed_cost)
    expected_balance = current_balance + monthly_gap
    shortfall = max(0, -expected_balance)

    # 당장 고정지출을 낼 수 있는지(유동성 위기) 및 일일 가용액 계산
    immediate_free_cash = current_balance - expected_fixed_cost
    daily_budget = None
    if days_left and days_left > 0:
        daily_budget = max(0, immediate_free_cash / days_left)

    # 정밀 위험 수준 판정 (4단계)
    # 1. 매우 위험: 월말 적자 확정(expected_balance < 0)이거나, 당장 고정지출도 못 내는 상태(immediate_free_cash < 0)
    # 2. 위험: 월말 잔액이 10만 원 미만이거나, 남은 기간 일일 가용액이 7,000원 미만(최소 식비 불가)
    # 3. 주의: 월수지가 적자(monthly_gap < 0)이거나 월말 잔액이 30만 원 미만
    # 4. 안전: 월수지가 흑자이고 월말 잔액이 30만 원 이상
    reasons = []
    if expected_balance < 0:
        reasons.append(f"월말 예상 잔액이 {expected_balance:,.0f}원으로 적자 예상")
    if immediate_free_cash < 0:
        reasons.append(f"현재 잔액({current_balance:,.0f}원)이 예정 고정지출({expected_fixed_cost:,.0f}원)보다 부족")
    if daily_budget is not None and daily_budget < 7000:
        reasons.append(f"하루 가용 예산이 {daily_budget:,.0f}원으로 최소 생활비(7,000원) 미만")

    if expected_balance < 0 or immediate_free_cash < 0:
        level = "매우 위험"
    elif expected_balance < 100000 or (daily_budget is not None and daily_budget < 7000):
        level = "위험"
    elif monthly_gap < 0 or expected_balance < 300000:
        level = "주의"
    else:
        level = "안전"

    explanation = (
        f"월수입 {monthly_income:,.0f}원, 변동지출 {monthly_expense:,.0f}원, "
        f"예정 고정지출 {expected_fixed_cost:,.0f}원 기준으로 월간 수지는 {monthly_gap:+,.0f}원입니다. "
        f"현재 잔액 {current_balance:,.0f}원을 반영한 월말 예상 잔액은 {expected_balance:,.0f}원이며, "
        f"금융 위험 수준은 **'{level}'**입니다."
    )
    if reasons:
        explanation += f" (판단 근거: {', '.join(reasons)})"
    if shortfall > 0:
        explanation += f" 부족한 생활비 약 {shortfall:,.0f}원을 메우기 위한 지원정책 및 단기 일자리 확보가 필요합니다."
    if daily_budget is not None:
        if daily_budget > 0:
            explanation += f" 남은 {days_left}일 동안 하루 최대 {daily_budget:,.0f}원 이내로 지출해야 합니다."
        else:
            explanation += f" 현재 잔액이 예정 고정지출보다 적어 남은 {days_left}일 동안 추가 지출 여력이 없습니다(0원)."
    explanation += " (참고용 계산이며 실제 지원 자격이나 수급 가능성을 확정하지 않습니다.)"

    return {
        "monthly_gap": monthly_gap,
        "expected_balance": expected_balance,
        "shortfall": shortfall,
        "daily_budget": daily_budget,
        "risk_level": level,
        "needs_support": level in ("위험", "매우 위험"),
        "explanation": explanation,
    }


@tool
def analyze_finance(
    monthly_income: float,
    monthly_expense: float,
    current_balance: float,
    expected_fixed_cost: float = 0,
    days_left: int = 0,
) -> str:
    """대학생의 금융 상태를 분석한다. 월수입, 월지출, 현재 잔액, 예상 고정지출(원 단위)과
    선택적으로 다음 지원금/수입까지 남은 일수를 받아 예상 잔액, 생활비 부족 금액,
    하루 최대 지출 가능액, 위험 수준(안전/주의/위험/매우 위험)을 계산한다."""
    try:
        values = [monthly_income, monthly_expense, current_balance, expected_fixed_cost]
        if any(v is None for v in values):
            raise ValueError("입력값 누락")
        if monthly_income < 0 or monthly_expense < 0 or expected_fixed_cost < 0:
            raise ValueError("수입, 지출, 고정지출은 0 이상이어야 합니다.")
        if days_left is not None and days_left < 0:
            raise ValueError("남은 일수는 0 이상이어야 합니다.")
        result = calculate_finance(
            monthly_income,
            monthly_expense,
            current_balance,
            expected_fixed_cost,
            days_left or None,
        )
        return json.dumps(
            {"status": "ok", "source": "calculation", "message": result["explanation"], "data": result},
            ensure_ascii=False,
        )
    except Exception as e:
        return json.dumps(
            {"status": "error", "source": "calculation", "message": f"금융 분석 중 오류: {e}", "data": {}},
            ensure_ascii=False,
        )
