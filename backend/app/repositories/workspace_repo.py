"""Workspace-scoped SQLAlchemy 2.x repository helpers."""

from __future__ import annotations

import uuid
from typing import Any, TypeVar

from fastapi import HTTPException, status
from sqlalchemy import asc, desc
from sqlalchemy.orm import Query, Session

from app.database.base import Base

ModelT = TypeVar("ModelT", bound=Base)


def paginate_query(
    query: Query[ModelT],
    *,
    page: int = 1,
    page_size: int = 20,
    order_by_col: Any = None,
    sort_dir: str = "desc",
) -> tuple[list[ModelT], int]:
    """Apply total count, deterministic sorting, and limit/offset pagination."""
    total = query.count()
    if order_by_col is not None:
        query = query.order_by(asc(order_by_col) if sort_dir.lower() == "asc" else desc(order_by_col))
    items = query.offset((page - 1) * page_size).limit(page_size).all()
    return items, total


def get_workspace_record(
    db: Session,
    model: type[ModelT],
    workspace_id: uuid.UUID,
    record_id: uuid.UUID,
    *,
    include_deleted: bool = False,
) -> ModelT | None:
    """Fetch a single record strictly scoped to workspace_id."""
    q = db.query(model).filter(
        model.id == record_id,  # type: ignore[attr-defined]
        model.workspace_id == workspace_id,  # type: ignore[attr-defined]
    )
    if not include_deleted and hasattr(model, "deleted_at"):
        q = q.filter(model.deleted_at.is_(None))  # type: ignore[attr-defined]
    return q.first()


def assert_belongs_to_workspace(
    db: Session,
    model: type[ModelT],
    workspace_id: uuid.UUID,
    record_id: uuid.UUID | None,
    *,
    label: str = "Resource",
) -> ModelT | None:
    """Ensure a referenced foreign key belongs to the caller's workspace (never cross-tenant)."""
    if record_id is None:
        return None
    record = get_workspace_record(db, model, workspace_id, record_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Referenced {label} does not exist in this workspace.",
        )
    return record
