"""질문 기록에 개인정보가 남지 않고 90일이 지나면 지워지는지 확인한다."""

import sqlite3
import time
from datetime import datetime, timedelta

import pytest

from src.feedback import FeedbackManager
from src.logger_db import ChatLogger
from src.pii_redactor import redact
from src.query_retention import QUERY_TABLES, delete_old_queries
from src.sentiment_analyzer import SentimentAnalyzer
from src.user_recommender import UserRecommender
from src.user_segment import UserSegmenter

SECRETS = ["010-1234-5678", "900101-1234567", "hong@example.com"]
QUERY = f"연락처는 {SECRETS[0]}이고 주민번호는 {SECRETS[1]}입니다. {SECRETS[2]}로 답 주세요"


@pytest.fixture
def stores(tmp_path):
    """질문을 저장하는 모든 기능에 같은 질문을 기록한다."""
    data, logs = tmp_path / "data", tmp_path / "logs"
    data.mkdir()
    logs.mkdir()
    chat = ChatLogger(str(logs / "chat_logs.db"))
    chat.log_query(QUERY, "GENERAL", response_preview=QUERY)
    chat.close()
    SentimentAnalyzer(db_path=str(data / "sentiment.db")).analyze_and_store(QUERY, "s1")
    UserRecommender(db_path=str(data / "user_profiles.db")).record_query("s1", QUERY, "GENERAL")
    segmenter = UserSegmenter(db_path=str(data / "segments.db"))
    segmenter.classify_user("s1", QUERY)
    segmenter.classify_user("s1", QUERY)
    return data, logs


def _rows(data, logs, folder, filename, table):
    with sqlite3.connect((data if folder == "data" else logs) / filename) as conn:
        return conn.execute(f"SELECT * FROM {table}").fetchall()


@pytest.mark.parametrize("folder,filename,table,_column", QUERY_TABLES)
def test_stored_query_has_no_personal_data(stores, folder, filename, table, _column):
    rows = _rows(*stores, folder, filename, table)
    assert rows and "연락처는" in str(rows)
    assert not [s for s in SECRETS if s in str(rows)]


def test_feedback_comment_has_no_personal_data(tmp_path):
    path = tmp_path / "feedback.db"
    FeedbackManager(db_path=str(path)).save_feedback("q1", "unhelpful", QUERY)
    assert not [s for s in SECRETS if s.encode() in path.read_bytes()]


@pytest.mark.parametrize("folder,filename,table,column", QUERY_TABLES)
def test_only_old_queries_are_deleted(stores, folder, filename, table, column):
    data, logs = stores
    path = (data if folder == "data" else logs) / filename
    kept = len(_rows(data, logs, folder, filename, table))
    assert delete_old_queries(str(data), str(logs))[table] == 0
    assert len(_rows(data, logs, folder, filename, table)) == kept

    with sqlite3.connect(path) as conn:
        now = conn.execute(f"SELECT {column} FROM {table}").fetchone()[0]
        if isinstance(now, str):
            old = (datetime.now() - timedelta(days=92)).isoformat()
        else:
            old = time.time() - 92 * 86400
        conn.execute(f"UPDATE {table} SET {column} = ?", (old,))
    assert delete_old_queries(str(data), str(logs))[table] == kept
    assert _rows(data, logs, folder, filename, table) == []


def test_missing_databases_are_skipped(tmp_path):
    assert delete_old_queries(str(tmp_path), str(tmp_path)) == {}


@pytest.mark.parametrize("text", ["900101-1234567입니다", "9001011234567이고", "000101-7234567번"])
def test_resident_number_followed_by_korean(text):
    assert redact(text).startswith("[REDACTED_JUMIN]")


def test_customs_numbers_are_kept():
    text = "관세법 제190조, 신고번호 12345-24-123456M, 125번"
    assert redact(text) == text


def test_server_deletes_old_queries_daily():
    from web_server import task_scheduler
    task = next(t for t in task_scheduler.list_tasks() if t["name"] == "delete_old_queries")
    assert task["enabled"]
