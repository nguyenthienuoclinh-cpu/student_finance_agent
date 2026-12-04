from core.base import SearchProvider, SearchResult, ProviderResponse
from core.registry import register


@register
class RagPolicyProvider(SearchProvider):
    """금융 지원/청년 정책 문서를 벡터DB에서 검색한다. (Drive 문서 우선, 없으면 샘플 문서)"""
    name = "rag_policy"
    kind = "support"

    def search(self, query: str = "", k: int = 4, **filters) -> ProviderResponse:
        if not query or not query.strip():
            return ProviderResponse("error", self.name, "검색어가 비어 있습니다.")
        try:
            from rag import builder
            hits = builder.search(query.strip(), k=k)
            mode = builder.get_mode()
        except Exception as e:
            return ProviderResponse("error", self.name, f"RAG 검색 실패: {e}")

        if not hits:
            return ProviderResponse("empty", self.name, "관련 문서를 찾지 못했습니다.")

        results = []
        for doc, score in hits:
            m = doc.metadata
            status = m.get("상태", "")
            missing = []
            if status == "샘플초안":
                missing.append("샘플 초안(공식 원문 아님) - 공식 사이트에서 확인 필요")
            elif status != "공식원문":
                missing.append("출처·원문 여부 확인 필요")
            if not m.get("URL"):
                missing.append("공식 URL 미표기")
            results.append(
                SearchResult(
                    title=m.get("제목", "제목 없음"),
                    source="rag",
                    provider=self.name,
                    url=m.get("URL"),
                    fields={
                        "분류": m.get("분류"),
                        "출처기관": m.get("출처"),
                        "문서상태": status,
                        "자료모드": mode,
                        "파일": m.get("file"),
                        "내용": doc.page_content,
                        "거리점수": round(float(score), 4),
                    },
                    missing=missing,
                    is_demo=(mode == "seed"),
                )
            )
        note = "Drive 문서 기반" if mode == "drive" else "Drive 문서 없음 → 샘플 문서(기본 지식)로 대체"
        return ProviderResponse("ok", self.name, f"문서 {len(results)}건 검색 ({note})", results)
