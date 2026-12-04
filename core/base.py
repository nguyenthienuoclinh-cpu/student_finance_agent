from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class SearchResult:
    """모든 Provider가 반환하는 표준 형식. 없는 정보는 None/missing으로 두고 임의로 채우지 않는다."""
    title: str
    source: str
    provider: str
    url: str | None = None
    fields: dict[str, Any] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    is_demo: bool = False

    def to_dict(self):
        return asdict(self)


@dataclass
class ProviderResponse:
    status: str                      # "ok" | "empty" | "error"
    provider: str
    message: str = ""
    results: list[SearchResult] = field(default_factory=list)

    def to_dict(self):
        return {
            "status": self.status,
            "provider": self.provider,
            "message": self.message,
            "results": [r.to_dict() for r in self.results],
        }


class SearchProvider(ABC):
    """데이터 소스가 따라야 하는 공통 규칙."""
    name: str = "unnamed"
    kind: str = ""                   # "support" 또는 "jobs"
    enabled: bool = True

    @abstractmethod
    def search(self, query: str = "", **filters) -> ProviderResponse:
        """예외는 밖으로 던지지 말고 ProviderResponse(status="error")로 반환한다."""
