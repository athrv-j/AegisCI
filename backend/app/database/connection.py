"""Neon PostgreSQL SQLAlchemy 2.x engine and session lifecycle management."""

from __future__ import annotations

import logging
import time
from collections.abc import Generator
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, QueuePool

from app.core.config import Settings, get_settings
from app.core.logging import redact_database_url

logger = logging.getLogger(__name__)

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _build_connect_args(url: str, settings: Settings) -> dict[str, Any]:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    is_local = host in {"localhost", "127.0.0.1", "::1"}
    connect_args: dict[str, Any] = {
        "connect_timeout": settings.db_connect_timeout,
    }
    if not is_local:
        connect_args["sslmode"] = settings.db_ssl_mode
    return connect_args


def create_neon_engine(settings: Settings | None = None) -> Engine:
    """Create a SQLAlchemy 2.x engine configured for Neon PostgreSQL (psycopg 3)."""
    cfg = settings or get_settings()
    url = cfg.effective_database_url
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set a Neon PostgreSQL connection string in environment variables."
        )

    connect_args = _build_connect_args(url, cfg)

    if cfg.db_use_null_pool:
        logger.info(
            "Initializing Neon engine with NullPool",
            extra={"event": "db_engine_init"},
        )
        return create_engine(
            url,
            poolclass=NullPool,
            echo=cfg.db_echo,
            connect_args=connect_args,
            future=True,
        )

    logger.info(
        "Initializing Neon engine with QueuePool for %s",
        redact_database_url(url),
        extra={"event": "db_engine_init"},
    )
    return create_engine(
        url,
        poolclass=QueuePool,
        pool_size=cfg.db_pool_size,
        max_overflow=cfg.db_max_overflow,
        pool_timeout=cfg.db_pool_timeout,
        pool_recycle=cfg.db_pool_recycle,
        pool_pre_ping=True,
        echo=cfg.db_echo,
        connect_args=connect_args,
        future=True,
    )


def get_engine() -> Engine:
    """Return lazily initialized singleton SQLAlchemy engine."""
    global _engine
    if _engine is None:
        _engine = create_neon_engine()
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return lazily initialized SQLAlchemy session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
    return _session_factory


def dispose_engine() -> None:
    """Safely dispose active database engine connections on shutdown."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
        logger.info("Disposed Neon PostgreSQL engine", extra={"event": "db_engine_disposed"})
    _engine = None
    _session_factory = None


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session with safe rollback."""
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database_health(settings: Settings | None = None) -> dict[str, Any]:
    """Execute a real connectivity check (`SELECT 1`) against Neon PostgreSQL.

    Never returns raw credentials or sensitive driver tracebacks.
    """
    cfg = settings or get_settings()
    if not cfg.is_database_configured:
        return {
            "status": "unconfigured",
            "database": "neon_postgresql",
            "latency_ms": None,
            "message": "DATABASE_URL is not configured.",
        }

    started = time.perf_counter()
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "status": "healthy",
            "database": "neon_postgresql",
            "latency_ms": latency_ms,
            "message": "Database connection verified.",
        }
    except SQLAlchemyError as exc:
        logger.error(
            "Database health check failed (%s): %s",
            type(exc).__name__,
            redact_database_url(cfg.effective_database_url),
            extra={"event": "db_health_failed"},
        )
        return {
            "status": "unhealthy",
            "database": "neon_postgresql",
            "latency_ms": None,
            "message": "Unable to establish database connection.",
        }
    except Exception as exc:
        logger.error(
            "Unexpected database health error (%s)",
            type(exc).__name__,
            extra={"event": "db_health_failed"},
        )
        return {
            "status": "unhealthy",
            "database": "neon_postgresql",
            "latency_ms": None,
            "message": "Unexpected error verifying database connectivity.",
        }
