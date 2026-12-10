from importlib import import_module

__all__ = ["Base", "SessionLocal", "engine", "get_db", "models"]


def __getattr__(name: str):
    if name == "models":
        return import_module(".models", __name__)
    if name in {"Base", "SessionLocal", "engine", "get_db"}:
        return getattr(import_module(".database", __name__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
