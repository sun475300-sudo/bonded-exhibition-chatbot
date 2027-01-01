"""알림 규칙을 실행하고 새 알림을 Slack으로 보낸다.

``SLACK_WEBHOOK_URL``이 비어 있으면 알림 센터에만 저장하고 외부로 보내지 않는다.
"""

from src.alert_center import SEVERITY_LEVELS
from src.slack_batcher import SlackBatcher
from src.slack_notifier import SlackNotifier


def send_to_slack(alerts: list[dict], notifier: SlackNotifier | None = None) -> bool:
    """알림 여러 건을 메시지 하나로 묶어 보낸다. 보냈으면 True, 전송에 실패하면 예외."""
    notifier = notifier or SlackNotifier()
    if not alerts or notifier.dry_run:
        return False

    severity = max((a["severity"] for a in alerts), key=SEVERITY_LEVELS.index)

    def post(_channel: str, text: str) -> bool:
        if not notifier.send_alert(f"챗봇 알림 {len(alerts)}건", text, severity):
            raise RuntimeError("Slack 전송 실패")
        return True

    batcher = SlackBatcher(post)
    for alert in alerts:
        batcher.submit("alerts", f"[{alert['severity']}] {alert['title']}: {alert['message']}")
    batcher.flush()
    errors = batcher.pop_errors()
    if errors:
        raise errors[0]  # 예약 작업 기록에 실패로 남긴다
    return True


def run_alert_checks(engine, notifier: SlackNotifier | None = None) -> str:
    """예약 작업용. 읽지 않은 같은 종류의 알림이 있으면 다시 만들지 않는다."""
    alerts = engine.run_all_checks(skip_unread=True)
    sent = send_to_slack(alerts, notifier)
    return f"새 알림 {len(alerts)}건, Slack 전송 {'함' if sent else '안 함'}"
