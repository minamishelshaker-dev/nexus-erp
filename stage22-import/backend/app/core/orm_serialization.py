"""Async-safe serialization of SQLAlchemy objects.

Pydantic ``from_attributes`` reads every schema field with ``getattr``. In an async
application, reading a relationship that was not eagerly loaded triggers a lazy load
and raises ``MissingGreenlet`` (HTTP 500). This module wraps ORM instances in a thin
proxy used only at serialization time: relationships that are not loaded read as an
empty list / ``None`` instead of raising. Endpoints that want the nested data must
load it explicitly (``selectinload``/``refresh``); everything else degrades to empty
nested data instead of failing the whole response.
"""
from typing import Any

from sqlalchemy import inspect as sa_inspect
from sqlalchemy.exc import InvalidRequestError, MissingGreenlet
from sqlalchemy.orm.exc import DetachedInstanceError

_SAFE_ERRORS = (MissingGreenlet, InvalidRequestError, DetachedInstanceError)


def _is_orm(value: Any) -> bool:
    return hasattr(value, "_sa_instance_state")


class SafeORM:
    __slots__ = ("_obj", "_state", "_rels")

    def __init__(self, obj: Any) -> None:
        state = sa_inspect(obj)
        object.__setattr__(self, "_obj", obj)
        object.__setattr__(self, "_state", state)
        object.__setattr__(self, "_rels", state.mapper.relationships)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        rels = self._rels
        if name in rels.keys():
            if name in self._state.unloaded:
                return [] if rels[name].uselist else None
            return wrap(getattr(self._obj, name))
        try:
            return wrap(getattr(self._obj, name))
        except _SAFE_ERRORS:
            return None


def wrap(value: Any) -> Any:
    if isinstance(value, SafeORM):
        return value
    if _is_orm(value):
        return SafeORM(value)
    if isinstance(value, (list, tuple, set)):
        return [wrap(item) for item in value]
    if isinstance(value, dict):
        return {key: wrap(item) for key, item in value.items()}
    return value


def install() -> None:
    """Patch FastAPI response serialization and ``BaseModel.model_validate``."""
    import fastapi.routing as routing
    from pydantic import BaseModel

    if getattr(routing, "_nexus_safe_orm", False):
        return

    original_serialize = routing.serialize_response

    async def serialize_response(*args: Any, **kwargs: Any) -> Any:
        if "response_content" in kwargs:
            kwargs["response_content"] = wrap(kwargs["response_content"])
        return await original_serialize(*args, **kwargs)

    routing.serialize_response = serialize_response
    routing._nexus_safe_orm = True

    original_validate = BaseModel.model_validate.__func__

    def model_validate(cls, obj, *args, **kwargs):  # type: ignore[no-untyped-def]
        if _is_orm(obj):
            obj = SafeORM(obj)
        return original_validate(cls, obj, *args, **kwargs)

    BaseModel.model_validate = classmethod(model_validate)
