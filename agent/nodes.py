import json
from agent import safety
from agent.parse import understand
from tools.finance import analyze_finance
from tools.search_support import search_support
from tools.search_jobs import search_jobs
from tools.match_jobs import match_jobs

VERSION = "v3"
USE_LLM = True                         # False면 입력 해석에 LLM을 쓰지 않는다(테스트·비용 절감)
SUPPORT_QUERY = "청년 월세 생활비 지원"   # 위험 구간 자동 검색에 쓰는 검색어
RISKY = ("위험", "매우 위험")


def _j(s):
    try:
        return json.loads(s)
    except Exception:
        return {"status": "error", "message": "Tool 응답을 읽을 수 없습니다.", "data": {}}


def understand_node(state):
    """입력 정리 → 의도·값 추출 → 필수 정보 확인. 매 새 턴마다 이전 턴의 조회 결과를 초기화한다."""
    text, flags = safety.sanitize_input(state.get("user_input"))
    u = understand(
        text,
        prev_profile=state.get("profile"),
        prev_intent=state.get("intent"),
        use_llm=USE_LLM,
        prev_finance_profile=state.get("finance_profile"),
    )
    trace = [
        f"understand: intent={u['intent']}, 부족 정보 {len(u['missing'])}개, "
        f"금융표시={'Y' if u['show_finance'] else 'N'}, LLM {'사용' if u['llm_used'] else '미사용'}"
    ]
    trace += [f"sanitize: {f}" for f in flags]
    fp = u["finance_profile"]
    return {
        "user_input": text,
        "finance_profile": fp,
        "profile": u["profile"],
        "turn_intent": u["turn_intent"],
        "intent": u["intent"],
        "topic": u["topic"],
        "search_region": u["search_region"],
        "search_job_type": u["search_job_type"],
        "search_work_days": u["search_work_days"],
        "search_work_time": u["search_work_time"],
        "statewide": u["statewide"],
        "show_finance": u["show_finance"],
        "missing": u["missing"],
        "ask": u["ask"],
        "pending_ask": bool(u["ask"]),
        "finance": {},
        "risk_level": fp.get("risk_level") or "",
        "job_results": {},
        "support_results": {},
        "results": {},
        "answer": "",
        "trace": trace,
    }


def ask_node(state):
    """정보가 부족하거나 모호하면 도구를 실행하지 않고 사용자에게 되묻는다(Human-in-the-loop)."""
    return {
        "answer": state.get("ask") or "",
        "pending_ask": True,
        "trace": list(state.get("trace") or []) + ["ask: 되묻기"],
    }


def finance_node(state):
    """analyze_finance Tool로 예상 잔액·부족액·위험 수준을 계산해 finance_profile에 영속화한다."""
    p = state.get("profile") or state.get("finance_profile") or {}
    out = _j(
        analyze_finance.invoke({
            "monthly_income": p["monthly_income"],
            "monthly_expense": p["monthly_expense"],
            "current_balance": p["current_balance"],
            "expected_fixed_cost": p["expected_fixed_cost"],
            "days_left": p.get("days_left") or 0,
        })
    )
    trace = list(state.get("trace") or [])
    if out.get("status") != "ok":
        trace.append("tool: analyze_finance → error")
        return {
            "ask": f"{out.get('message', '금융 분석에 실패했습니다.')}\n금액을 다시 확인해서 알려 주세요.",
            "pending_ask": True,
            "trace": trace,
        }
    d = out["data"]
    trace.append(f"tool: analyze_finance → {d['risk_level']}")
    fp = dict(state.get("finance_profile") or {})
    for k in ("monthly_income", "monthly_expense", "current_balance", "expected_fixed_cost", "days_left"):
        if p.get(k) is not None:
            fp[k] = p[k]
    fp["risk_level"] = d["risk_level"]
    fp["deficit"] = d["shortfall"]
    return {
        "finance_profile": fp,
        "finance": d,
        "risk_level": d["risk_level"],
        "show_finance": True,
        "results": {**(state.get("results") or {}), "finance": out},
        "trace": trace,
    }


def auto_tools_node(state):
    """위험·매우 위험일 때 지원정책 검색 → 채용공고 검색 → 일자리 매칭을 자동 실행한다."""
    p = state.get("profile") or {}
    fin = state.get("finance") or {}
    risk = state.get("risk_level") or (state.get("finance_profile") or {}).get("risk_level") or ""
    region = state.get("search_region") or p.get("region") or ""
    job_kw = state.get("search_job_type") or p.get("job_keyword") or ""
    trace = list(state.get("trace") or [])

    sup = _j(search_support.invoke({"query": SUPPORT_QUERY, "region": region, "risk_level": risk, "need_type": ""}))
    trace.append(f"tool: search_support → {sup.get('status')}")

    jobs_raw = search_jobs.invoke({"region": region, "keyword": job_kw})
    jobs = _j(jobs_raw)
    trace.append(f"tool: search_jobs → {jobs.get('status')}")

    match = None
    if jobs.get("status") == "ok":
        deficit = fin.get("shortfall") or (state.get("finance_profile") or {}).get("deficit") or 0
        match = _j(
            match_jobs.invoke({
                "deficit_amount": deficit,
                "jobs_json": jobs_raw,
                "region": region,
                "keyword": job_kw,
                "desired_hourly_wage": p.get("desired_hourly_wage") or 0,
                "available_hours": p.get("available_hours") or 0,
            })
        )
        trace.append(f"tool: match_jobs → {match.get('status')}")
    else:
        trace.append("tool: match_jobs 건너뜀(평가할 공고 없음)")

    clean, n = safety.scrub_tree({"support": sup, "jobs": jobs, "match": match})
    if n:
        trace.append(f"safety: 외부 데이터에서 지시처럼 보이는 문구 {n}건 제거")
    return {
        "support_results": clean.get("support") or {},
        "job_results": {"jobs": clean.get("jobs"), "match": clean.get("match")},
        "results": {**(state.get("results") or {}), **clean},
        "trace": trace,
    }


def route_after_understand(state):
    if state.get("ask"):
        return "ask"
    return "finance" if state.get("intent") in ("finance", "finance_job") else "agent"


def route_after_finance(state):
    if state.get("ask"):
        return "ask"
    if state.get("intent") == "finance" and state.get("risk_level") not in RISKY:
        return "compose"
    return "auto_tools" if state.get("risk_level") in RISKY else "agent"
