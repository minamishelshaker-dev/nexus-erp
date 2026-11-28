"""Routers for modules that exist only as scaffolding (no ORM models or tables yet).

The HR, Projects and POS endpoint files reference placeholder classes instead of
mapped models, so every call ended in an HTTP 500. They now answer 501 explicitly
until the modules are really implemented.
"""
from fastapi import APIRouter, HTTPException, status


def _build(prefix: str, name: str) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[f"{name} (not implemented)"])

    @router.api_route(
        "/{path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    async def not_implemented(path: str):
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=f"The {name} module is not implemented yet.",
        )

    return router


hr_router = _build("/hr", "HR")
projects_router = _build("/projects", "Projects")
pos_router = _build("/pos", "POS")
