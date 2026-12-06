import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from agent.parse import extract_rules, parse_won, understand  # noqa: E402

RUN_LLM_CHECK = os.environ.get("RUN_LIVE_LLM") == "1"


def main():
    results = []

    def check(name, cond, detail=""):
        ok = bool(cond)
        results.append(ok)
        print(("✅" if ok else "❌"), name, ("" if ok else f"→ {detail}"))

    print("━━━ 금액 파싱 ━━━")
    for s, want in [
        ("40만원", 400000),
        ("1만5천원", 15000),
        ("150,000원", 150000),
        ("3천원", 3000),
        ("1만 5천원", 15000),
        ("abc", None),
        (None, None),
    ]:
        check(f"parse_won({s!r})", parse_won(s) == want, parse_won(s))

    print("\n━━━ 값 추출 ━━━")
    r = extract_rules("수입 40만원 지출 70만원 잔액 15만원 고정지출 30만원 14일 남았어")
    check(
        "박민수 시나리오",
        r == {
            "expected_fixed_cost": 300000,
            "monthly_income": 400000,
            "monthly_expense": 700000,
            "current_balance": 150000,
            "days_left": 14,
        },
        r,
    )
    r = extract_rules("월세 40만원 나가고 수입이 25만원, 지출 50만원, 통장에 8만원")
    check(
        "월세·통장에 표현",
        (r.get("expected_fixed_cost"), r.get("monthly_income"), r.get("monthly_expense"), r.get("current_balance"))
        == (400000, 250000, 500000, 80000),
        r,
    )
    r = extract_rules("고정지출은 없어")
    check("고정지출 없음 → 0", r.get("expected_fixed_cost") == 0, r)
    r = extract_rules("시흥에서 평일 저녁 카페 알바 찾아줘")
    check(
        "지역·요일·시간대·직종",
        (r.get("region"), r.get("work_days"), r.get("work_time"), r.get("job_keyword"))
        == ("시흥", "평일", "저녁", "카페"),
        r,
    )
    r = extract_rules("시급 12000원 이상이고 20시간 가능해")
    check("희망 시급·가능 시간", (r.get("desired_hourly_wage"), r.get("available_hours")) == (12000, 20), r)

    r_pos = extract_rules("300,000원 550,000원 50,000원 150,000원 시흥 평일")
    check(
        "순서 기반 금액 매핑",
        (
            r_pos.get("monthly_income"),
            r_pos.get("monthly_expense"),
            r_pos.get("current_balance"),
            r_pos.get("expected_fixed_cost"),
            r_pos.get("region"),
            r_pos.get("work_days"),
        )
        == (300000, 550000, 50000, 150000, "시흥", "평일"),
        r_pos,
    )

    print("\n━━━ 의도·되묻기 (use_llm=False) ━━━")
    u = understand("시흥에서 평일 저녁 카페 알바 찾아줘", use_llm=False)
    check("job, 필수 정보 충족", u["intent"] == "job" and not u["missing"] and u["ask"] is None, u)
    u_city_only = understand("시흥 카페 알바 찾아줘", use_llm=False)
    check(
        "시흥 카페 알바(지역+직종) → 바로 조회, 금융표시 N",
        u_city_only["intent"] == "job" and not u_city_only["missing"] and not u_city_only["show_finance"],
        u_city_only,
    )
    u_short = understand("단기 알바 찾아줘", use_llm=False)
    check(
        "단기 알바(지역 미입력) → Human-in-the-loop 되묻기",
        u_short["intent"] == "job" and u_short["missing"] == ["region", "work_days"] and u_short["ask"],
        u_short,
    )
    u_gg = understand("잡아바에 경기도 아르바이트는 없어?", use_llm=False)
    check(
        "경기도 전체 알바 요청 → 되묻기 없이 진행",
        u_gg["intent"] == "job" and u_gg["statewide"] and not u_gg["missing"] and not u_gg["show_finance"],
        u_gg,
    )
    u2 = understand("알바 추천해줘", use_llm=False)
    check("job, 지역·요일 되묻기", u2["intent"] == "job" and u2["missing"] == ["region", "work_days"] and u2["ask"], u2)
    u3 = understand("시흥, 평일 저녁", prev_profile=u2["profile"], prev_intent="job", use_llm=False)
    check("되묻기 답변 이어받기", u3["intent"] == "job" and not u3["missing"], u3)
    u4 = understand("생활비가 부족한데 알바 구하고 싶어", use_llm=False)
    check("finance_job, 금융 4항목 되묻기", u4["intent"] == "finance_job" and len(u4["missing"]) == 4, u4)
    u5 = understand("국가장학금 신청 방법", use_llm=False)
    check("scholarship, 되묻기 없음", u5["intent"] == "scholarship" and u5["ask"] is None, u5)
    u6 = understand("월세 지원 알려줘", use_llm=False)
    check("support, 되묻기 없음", u6["intent"] == "support" and u6["ask"] is None, u6)
    u7 = understand("치킨 맛집", use_llm=False)
    check("의도 불명 → general 되묻기", u7["intent"] == "general" and u7["ask"], u7)
    u8 = understand("", use_llm=False)
    check("빈 입력 → general 되묻기", u8["intent"] == "general" and u8["ask"], u8)
    u9 = understand("수입 40만원 지출 70만원 잔액 15만원 고정지출 30만원 14일 남았어 알바 찾아줘", use_llm=False)
    check("finance_job, 모두 충족", u9["intent"] == "finance_job" and not u9["missing"] and u9["show_finance"], u9)
    u10 = understand("수입 40만원 지출 70만원 잔액 15만원 고정지출 30만원", use_llm=False)
    check("finance 단독 재무점검", u10["intent"] == "finance" and not u10["missing"] and u10["show_finance"], u10)
    u11 = understand(
        "경기도 알바 찾아줘",
        prev_profile={
            "monthly_income": 400000,
            "monthly_expense": 700000,
            "current_balance": 150000,
            "expected_fixed_cost": 300000,
            "region": "수원",
            "job_keyword": "카페",
        },
        prev_intent=None,
        use_llm=False,
    )
    check(
        "반복 의도 해제 및 경기도 전체 초기화",
        u11["intent"] == "job" and "region" not in u11["profile"] and "job_keyword" not in u11["profile"],
        u11,
    )
    u12 = understand(
        "내 재무 상태 다시 알려줘",
        prev_finance_profile={
            "monthly_income": 400000,
            "monthly_expense": 700000,
            "current_balance": 150000,
            "expected_fixed_cost": 300000,
        },
        prev_intent=None,
        use_llm=False,
    )
    check("재무 상태 직접 질문 → finance, show_finance=True", u12["intent"] == "finance" and u12["show_finance"], u12)
    u_labor = understand("아르바이트 시작하기 전에 대학생 근로계약서 작성이나 최저임금 관련해서 주의할 점도 알려줘.", use_llm=False)
    check(
        "근로계약서·최저임금 질문 → support, 되묻기 없음",
        u_labor["intent"] == "support" and not u_labor["missing"] and u_labor["ask"] is None,
        u_labor,
    )
    for kw_q in (
        "알바 주휴수당 조건이 뭐야?",
        "아르바이트 임금체불이나 부당대우 신고 방법",
        "대학생 알바 근로수칙이랑 근로기준 알려줘",
    ):
        u_k = understand(kw_q, use_llm=False)
        check(f"근로규정 키워드({kw_q[:12]}…) → support", u_k["intent"] == "support" and u_k["ask"] is None, u_k)

    if RUN_LLM_CHECK:
        print("\n━━━ LLM 확인 (2회 호출) ━━━")
        for s in ["돈이 너무 모자라서 걱정이야", "치킨 맛집"]:
            res = understand(s, use_llm=True)
            print(f"  {s!r} → {res['intent']} / LLM 사용 {res['llm_used']} / 추출 {res['profile']}")

    print(f"\n통과 {sum(results)}/{len(results)}  |  LLM 호출: {'2' if RUN_LLM_CHECK else '0'}회")
    assert all(results), f"{len(results) - sum(results)}건 실패"


if __name__ == "__main__":
    main()
