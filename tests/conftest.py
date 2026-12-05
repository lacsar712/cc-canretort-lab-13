# -*- coding: utf-8 -*-
"""每个测试一条独立 SQLite 库：避免 env/setdefault 抢进程级 DB 造成顺序依赖。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import db  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "canretort.sqlite3")
    db.ensure_db()
    yield
