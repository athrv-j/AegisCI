"""Re-runs the benchmark so the published results cannot go out of date."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import auth_rate_limiter
from app.database.connection import dispose_engine
from app.main import create_app
from scripts.benchmark_protection import run_benchmark

PUBLISHED = Path(__file__).resolve().parents[2] / "frontend" / "src" / "data" / "benchmark.json"


def test_benchmark_matches_the_published_results() -> None:
    dispose_engine()
    get_settings.cache_clear()
    auth_rate_limiter.reset()
    if not get_settings().is_database_configured:
        pytest.skip("DATABASE_URL not configured")
    try:
        with TestClient(create_app()) as client:
            report = run_benchmark(client)
    finally:
        dispose_engine()
        get_settings.cache_clear()
    published = json.loads(PUBLISHED.read_text(encoding="utf-8"))
    for key in ("cases", "summary", "preview_matches"):
        assert report[key] == published[key], f"Regenerate the benchmark: '{key}' changed."
