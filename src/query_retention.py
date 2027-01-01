"""오래된 질문 기록 삭제. 챗봇이 받은 질문은 90일만 보관한다."""

import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

RETENTION_DAYS = 90

# (폴더, DB 파일, 표, 시각 열). 질문을 저장하는 표를 새로 만들면 여기에도 넣는다.
QUERY_TABLES = [
    ("logs", "chat_logs.db", "chat_logs", "timestamp"),
    ("data", "sentiment.db", "sentiment_history", "created_at"),
    ("data", "user_profiles.db", "query_history", "timestamp"),
    ("data", "segments.db", "segment_history", "timestamp"),
    ("data", "segments.db", "user_segments", "updated_at"),
]


def delete_old_rows(path: str, table: str, column: str, retention_days: int = RETENTION_DAYS) -> int:
    """DB 파일 하나에서 보관 기간이 지난 행을 지우고, 지운 수를 돌려준다."""
    cutoff = (datetime.now() - timedelta(days=retention_days)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    with closing(sqlite3.connect(path, timeout=30)) as conn, conn:
        conn.execute("PRAGMA secure_delete = ON")  # 지운 글자가 파일에 남지 않게 덮어쓴다
        # 시각은 글자(날짜로 시작) 또는 숫자(유닉스 시각)로 저장되어 있다
        return conn.execute(
            f"DELETE FROM {table} WHERE CASE typeof({column})"
            f" WHEN 'text' THEN {column} < ? ELSE {column} < ? END",
            (cutoff.strftime("%Y-%m-%d"), cutoff.timestamp()),
        ).rowcount


def delete_old_queries(data_dir: str, logs_dir: str, retention_days: int = RETENTION_DAYS) -> dict:
    """보관 기간이 지난 질문 기록을 지우고, 표마다 지운 수를 돌려준다."""
    dirs = {"data": data_dir, "logs": logs_dir}
    deleted = {}
    for folder, filename, table, column in QUERY_TABLES:
        path = os.path.join(dirs[folder], filename)
        if not os.path.exists(path):
            continue
        deleted[table] = delete_old_rows(path, table, column, retention_days)
    return deleted
