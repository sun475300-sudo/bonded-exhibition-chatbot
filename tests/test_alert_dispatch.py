"""알림 규칙 예약 실행과 Slack 전송 연결 시험."""

import os
import sys
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.alert_center import AlertCenter, AlertRuleEngine
from src.alert_dispatch import run_alert_checks, send_to_slack
from src.faq_quality_checker import FAQQualityChecker
from src.satisfaction_tracker import SatisfactionTracker
from src.slack_notifier import SlackNotifier
from src.utils import load_json


@pytest.fixture
def engine(tmp_path):
    monitor = MagicMock()
    monitor.get_live_stats.return_value = {"unmatched_rate": 0.5}
    satisfaction = MagicMock()
    satisfaction.get_satisfaction_stats.return_value = {"total_queries": 10, "avg_satisfaction_score": 0.2}
    return AlertRuleEngine(AlertCenter(db_path=str(tmp_path / "alerts.db")), monitor, satisfaction)


@pytest.fixture
def notifier():
    """실제 전송 대신 내용을 모은다."""
    slack = SlackNotifier("https://hooks.slack.invalid/test")
    slack._send = MagicMock(return_value=True)
    return slack


def test_new_alerts_are_sent_as_one_message(engine, notifier):
    result = run_alert_checks(engine, notifier)

    assert result == "새 알림 2건, Slack 전송 함"
    notifier._send.assert_called_once()
    attachment = notifier._send.call_args.args[0]["attachments"][0]
    assert "챗봇 알림 2건" in attachment["title"]
    assert "[warning]" in attachment["text"] and "[critical]" in attachment["text"]
    assert attachment["color"] == "#ff0000"  # 가장 높은 심각도


def test_unread_alert_is_not_repeated_until_read(engine, notifier):
    run_alert_checks(engine, notifier)
    assert run_alert_checks(engine, notifier) == "새 알림 0건, Slack 전송 안 함"
    assert notifier._send.call_count == 1

    engine.alert_center.mark_all_read()
    assert run_alert_checks(engine, notifier) == "새 알림 2건, Slack 전송 함"


def test_without_webhook_alerts_are_only_stored(engine, monkeypatch):
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    assert run_alert_checks(engine) == "새 알림 2건, Slack 전송 안 함"
    assert engine.alert_center.get_unread_count() == 2


def test_send_failure_is_raised(notifier):
    notifier._send.return_value = False
    alert = {"severity": "warning", "title": "t", "message": "m"}
    with pytest.raises(RuntimeError):
        send_to_slack([alert], notifier)


def test_no_satisfaction_alert_without_records(tmp_path):
    engine = AlertRuleEngine(
        AlertCenter(db_path=str(tmp_path / "alerts.db")),
        satisfaction_tracker=SatisfactionTracker(db_path=str(tmp_path / "satisfaction.db")),
    )
    assert engine.check_satisfaction_drop() is None


def test_real_faq_has_no_unknown_legal_refs():
    checker = FAQQualityChecker(load_json("data/faq.json")["items"], load_json("data/legal_references.json"))
    assert checker.check_legal_refs() == []


def test_unknown_law_is_still_reported():
    checker = FAQQualityChecker(
        [{"id": "X", "legal_basis": ["없는법 제1조", "관세법 제190조"]}],
        {"references": [{"id": "a", "law_name": "관세법", "article": "제190조"}]},
    )
    assert checker.check_legal_refs() == [{"faq_id": "X", "invalid_refs": ["없는법 제1조"]}]


def test_alert_check_is_registered_hourly():
    from web_server import task_scheduler

    task = next(t for t in task_scheduler.list_tasks() if t["name"] == "alert_check")
    assert task["cron_expr"] == "0 * * * *"


def test_scheduler_can_be_turned_off(monkeypatch):
    import web_server

    start = MagicMock()
    monkeypatch.setattr(web_server.task_scheduler, "start_exclusive", start)
    monkeypatch.setenv("CHATBOT_SCHEDULER", "off")
    web_server.start_task_scheduler()
    start.assert_not_called()

    monkeypatch.delenv("CHATBOT_SCHEDULER")
    web_server.start_task_scheduler()
    start.assert_called_once()
