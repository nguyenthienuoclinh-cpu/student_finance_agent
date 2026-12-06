from tools.search_support import SAFETY_NOTICE

VERSION = "v2"
RISKY = ("위험", "매우 위험")
DISCLAIMER = (
    "※ 참고용 안내이며 지원 자격·수급 여부·채용 확정을 보장하지 않습니다. "
    "세부 조건과 최신 내용은 각 공고·정책 원문 링크에서 확인하세요."
)
CORE_AXES = ("급여", "근무시간", "지역", "접수기간")


def _short(s, n):
    s = str(s or "").replace("\n", " ").strip()
    return s if len(s) <= n else s[:n] + "…"


def support_section(sup):
    if not sup:
        return []
    if sup.get("status") == "error":
        return ["■ 지원정책 검색\n" + str(sup.get("message", "검색 중 오류가 발생했습니다."))]
    d = sup.get("data") or {}
    rag, gg, lines, sample = d.get("rag") or [], d.get("gg_api") or [], [], False
    if rag:
        lines.append("■ 지원정책 문서 (RAG)")
        for r in rag[:3]:
            is_sample = bool(r.get("시연용·샘플")) or r.get("문서상태") == "샘플초안"
            sample = sample or is_sample
            tag = " [샘플 초안]" if is_sample else ""
            url = f" · {r['공식URL']}" if r.get("공식URL") else ""
            lines.append(f"- {r.get('정책명')} ({r.get('출처기관') or '출처 미표기'}){tag}: {_short(r.get('내용'), 90)}{url}")
    if gg:
        lines.append("■ 경기도 지원정책 API (최신 공고, 지원금액·자격은 상세 페이지 확인)")
        for r in gg[:4]:
            period = f"{r.get('모집시작일') or '?'}~{r.get('모집종료일') or '?'}"
            lines.append(
                f"- [{r.get('관련도')}] {r.get('정책명')} ({r.get('제공기관') or '기관 미표기'}) · 모집 {period}"
                f" ({r.get('모집상태') or '상태 미표기'}) · {r.get('상세페이지') or '링크 없음'}"
            )
    elif d.get("gg_note"):
        lines.append("■ 경기도 지원정책 API\n" + d["gg_note"])
    if sample:
        lines.append("※ 위 문서(RAG)는 공식 문서가 없어 '샘플 초안'으로 대체한 내용입니다. 실제 신청 전 공식 안내를 확인하세요.")
    for n in d.get("notes") or []:
        lines.append("※ " + n)
    return ["\n".join(lines)] if lines else []


def jobs_section(jobs, match):
    if match and match.get("status") == "ok" and (match.get("data") or {}).get("ranking"):
        d = match["data"]
        lines = ["■ 추천 일자리 (적합도 순, 잡아바 채용정보 API 실제 공고)"]
        note = ((jobs or {}).get("data") or {}).get("region_note")
        if note:
            lines.append("※ " + note)
        for r in d["ranking"][:3]:
            lines.append(f"{r['순위']}위 {r.get('업체명')} - {_short(r.get('공고명'), 32)}")
            lines.append(
                f"   근무지역 {r.get('근무지역') or '미표기'} · 급여 {r.get('급여조건') or '미표기'} · "
                f"필요 근무시간 {r.get('필요근무시간')} · 접수 마감 {r.get('모집마감일') or '미표기'}"
            )
            lines.append(
                f"   점수 {r.get('획득점수')}/100 (평가 반영 {r.get('평가반영률')}%) · "
                f"근거: {'; '.join(r.get('추천근거') or []) or '없음'}"
            )
            ex = [e for e in r.get("평가제외_확인필요", []) if e.split(":")[0] in CORE_AXES]
            if ex:
                lines.append("   확인 필요: " + " / ".join(ex))
            for w in (r.get("공고형태주의"), r.get("지원자격주의")):
                if w:
                    lines.append("   ⚠ " + w)
            lines.append(f"   공고 원문: {r.get('공고원문URL') or '링크 없음'}")
        lines.append("※ 근무 요일·시간대와 수업 시간표 충돌 여부는 공고에 없어 직접 확인이 필요합니다. " + d.get("caveat", ""))
        return ["\n".join(lines)]
    if jobs and jobs.get("status") == "ok":
        data = jobs.get("data") or {}
        items = data.get("results") or []
        lines = ["■ 채용공고 (잡아바 채용정보 API 실제 공고)"]
        if data.get("region_note"):
            lines.append("※ " + data["region_note"])
        for x in items[:3]:
            lines.append(
                f"- {x.get('업체명')} | {_short(x.get('공고명'), 30)} | {x.get('근무지역')} | {x.get('급여조건')} | "
                f"마감 {x.get('모집마감일')} | {x.get('공고원문URL') or '링크 없음'}"
            )
            if x.get("공고형태주의"):
                lines.append("   ⚠ " + x["공고형태주의"])
        lines.append("※ 근무 요일·시간은 공고에 없어 원문에서 확인하세요.")
        return ["\n".join(lines)]
    if jobs:
        return ["■ 채용공고 검색\n" + str(jobs.get("message", "조회된 공고가 없습니다."))]
    return []


def compose_answer(state):
    res = state.get("results") or {}
    fin = state.get("finance") or {}
    fp = state.get("finance_profile") or {}
    show_fin = state.get("show_finance")
    if show_fin is None:
        show_fin = bool(fin)

    parts = []
    if show_fin and fin:
        parts.append("■ 금융 분석\n" + fin.get("explanation", ""))
    if res.get("agent_text"):
        parts.append("■ 답변\n" + res["agent_text"])
    if res.get("agent_error"):
        parts.append("※ " + res["agent_error"])
    parts += support_section(res.get("support"))
    parts += jobs_section(res.get("jobs"), res.get("match"))
    if not any(res.get(k) for k in ("agent_text", "support", "jobs", "match")) and not (show_fin and fin):
        parts.append("조건에 맞는 결과를 찾지 못했습니다. 지역·근무 요일·희망 직종을 알려 주시면 다시 찾아볼게요.")

    effective_risk = state.get("risk_level") or fp.get("risk_level") or ""
    if effective_risk in RISKY:
        notice = ((res.get("support") or {}).get("data") or {}).get("safety_notice") or SAFETY_NOTICE
        parts.append("⚠ " + notice)
    parts.append(DISCLAIMER)
    return "\n\n".join(parts)
