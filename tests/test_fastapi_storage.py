"""새 API 서버(app/)가 질문과 평가를 실제로 저장하는지 확인한다."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import pytest

pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture
def dbs(tmp_path, monkeypatch):
    monkeypatch.setenv("CHAT_LOG_DB", str(tmp_path / "chat_logs.db"))
    monkeypatch.setenv("FEEDBACK_DB", str(tmp_path / "feedback.db"))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def _rows(path, sql):
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(sql).fetchall()


def test_question_is_stored_without_personal_data(dbs):
    with TestClient(create_app()) as client:
        r = client.post("/api/v1/chat", json={"query": "010-1234-5678로 연락 주세요. 보세전시장이 뭔가요?"})
        assert r.status_code == 200
    ((query,),) = _rows(dbs / "chat_logs.db", "SELECT query FROM chat_logs")
    assert "보세전시장이 뭔가요?" in query
    assert "010-1234-5678" not in query


def test_feedback_is_stored_without_personal_data(dbs):
    with TestClient(create_app()) as client:
        ids = [
            client.post(
                "/api/v1/feedback",
                json={"query_id": "q1", "rating": "helpful", "comment": "me@example.com 으로 답 주세요"},
            ).json()["data"]["feedback_id"]
            for _ in range(2)
        ]
    rows = _rows(dbs / "feedback.db", "SELECT id, rating, comment FROM feedback ORDER BY id")
    assert [row[0] for row in rows] == ids
    assert rows[0][1] == "helpful"
    assert "me@example.com" not in rows[0][2]


def test_answer_is_returned_even_if_logging_fails(dbs):
    with TestClient(create_app()) as client:
        async def broken(*args, **kwargs):
            raise sqlite3.OperationalError("disk full")

        client.app.state.chat_log_repo.log_query = broken
        r = client.post("/api/v1/chat", json={"query": "보세전시장이 뭔가요?"})
    assert r.status_code == 200
    assert r.json()["data"]["response"]


def test_questions_older_than_90_days_are_deleted_on_start(dbs):
    with TestClient(create_app()) as client:
        client.post("/api/v1/chat", json={"query": "새 질문"})
    old = (datetime.now() - timedelta(days=91)).strftime("%Y-%m-%d %H:%M:%S")
    with closing(sqlite3.connect(dbs / "chat_logs.db")) as conn, conn:
        conn.execute("INSERT INTO chat_logs (timestamp, query) VALUES (?, '옛 질문')", (old,))

    with TestClient(create_app()) as client:
        # 삭제는 뒤에서 돌므로 끝날 때까지 잠깐 기다린다
        for _ in range(100):
            client.get("/api/v1/health")
            queries = _rows(dbs / "chat_logs.db", "SELECT query FROM chat_logs")
            if len(queries) == 1:
                break
    assert queries == [("새 질문",)]


def test_admin_stats_count_stored_rows(dbs):
    from web_server import jwt_auth

    headers = {"Authorization": f"Bearer {jwt_auth.generate_token('admin')}"}
    with TestClient(create_app()) as client:
        client.post("/api/v1/chat", json={"query": "보세전시장이 뭔가요?"})
        client.post("/api/v1/feedback", json={"query_id": "q1", "rating": "helpful"})
        data = client.get("/api/v1/admin/stats", headers=headers).json()["data"]
    assert data["chat"]["total_queries"] == 1
    assert data["feedback"]["helpful_count"] == 1
