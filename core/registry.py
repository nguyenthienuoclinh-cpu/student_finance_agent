import importlib
import pkgutil
from core.base import SearchProvider, ProviderResponse

_PROVIDERS: dict[str, SearchProvider] = {}
_PROVIDER_CLASSES: dict[str, type[SearchProvider]] = {}


def register(cls):
    """이름이 같으면 덮어쓰므로 중복 등록되지 않는다."""
    _PROVIDER_CLASSES[cls.name] = cls
    instance = cls()
    _PROVIDERS[instance.name] = instance
    return cls


def clear():
    _PROVIDERS.clear()


def autodiscover():
    """providers/ 아래 모든 .py를 import 하고 @register 된 모든 Provider를 등록한다."""
    import providers
    for _, modname, _ in pkgutil.walk_packages(providers.__path__, "providers."):
        try:
            importlib.import_module(modname)
        except Exception as e:
            print(f"[registry] {modname} 로딩 실패(건너뜀): {e}")
    for name, cls in _PROVIDER_CLASSES.items():
        if name not in _PROVIDERS:
            try:
                _PROVIDERS[name] = cls()
            except Exception as e:
                print(f"[registry] {name} 인스턴스 생성 실패(건너뜀): {e}")


def get_providers(kind: str) -> list[SearchProvider]:
    return [p for p in _PROVIDERS.values() if p.kind == kind and p.enabled]


def set_enabled(name: str, enabled: bool):
    if name in _PROVIDERS:
        _PROVIDERS[name].enabled = enabled


def search_all(kind: str, query: str = "", **filters) -> list[ProviderResponse]:
    """켜진 모든 Provider를 호출. 하나가 실패해도 나머지는 계속 진행."""
    responses = []
    for p in get_providers(kind):
        try:
            responses.append(p.search(query, **filters))
        except Exception as e:
            responses.append(ProviderResponse("error", p.name, f"예기치 않은 오류: {e}"))
    return responses


def list_providers():
    return [(p.name, p.kind, p.enabled) for p in _PROVIDERS.values()]
