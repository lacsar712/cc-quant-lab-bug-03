# -*- coding: utf-8 -*-
from pathlib import Path

import pytest
import pytest_asyncio

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def fp_db(tmp_path, monkeypatch):
    """隔离的同步 SQLite 连接，专供 quant-bug-03 指纹账册三测使用。"""
    db_path = str(tmp_path / "fp_quant_bug_03.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)
    from app.db import connect

    conn = connect(db_path)
    yield conn
    conn.close()


@pytest_asyncio.fixture
async def client(tmp_path, monkeypatch):
    db_file = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    from app.db import init_db
    from app.seed import seed_database

    init_db(str(db_file))
    seed_database(str(db_file))
    from app.main import app as quart_app

    async with quart_app.test_client() as c:
        yield c