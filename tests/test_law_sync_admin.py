"""법령 동기화 관리자 주소 시험. 외부 사이트에는 접속하지 않는다."""

import pytest
from flask import Flask

from src import law_auto_updater as lau
from src.law_sync_admin import register_law_sync_routes


class _AdmRul:
    def __init__(self, changes=0, fail=False):
        self.changes, self.fail = changes, fail

    def sync_all(self, allow_html_fallback=True):
        if self.fail:
            raise RuntimeError("boom")
        return {"changes_detected": self.changes, "errors": 0, "details": []}

    def update_legal_references(self):
        return {"updated": 0}


class _Law:
    def check_all(self):
        return {"changes_detected": 0, "errors": 0}

    def update_legal_references(self):
        return {"updated": 0}


@pytest.fixture(autouse=True)
def _no_singleton():
    lau.stop_auto_updater(timeout=1.0)
    yield
    lau.stop_auto_updater(timeout=1.0)


def _setup(tmp_path, admrul, on_synced=None):
    updater = lau.LawAutoUpdater(
        enabled=False, log_path=str(tmp_path / "law.log"),
        admrul_manager=admrul, law_manager=_Law(),
    )
    app = Flask(__name__)
    register_law_sync_routes(
        app, auth_required=lambda f: f, updater=updater, on_synced=on_synced
    )
    return app.test_client(), updater


def test_status_follows_manual_refresh(tmp_path):
    client, _ = _setup(tmp_path, _AdmRul(changes=1))
    before = client.get("/api/admin/law-sync/status").get_json()
    assert before["last_status"] == "never_run"
    assert client.post("/api/admin/law-sync/refresh").status_code == 200
    after = client.get("/api/admin/law-sync/status").get_json()
    assert (after["last_status"], after["last_changes"]) == ("ok", 1)
    # 자동 실행이 꺼져 있으므로 다음 실행 시각을 알려 주면 안 된다.
    assert after["running"] is False and after["next_run_at"] is None


def test_index_is_rebuilt_even_without_changes(tmp_path):
    """처음 받아 온 내용은 변경 0건으로 집계되지만 색인에는 반영해야 한다."""
    calls = []
    client, _ = _setup(tmp_path, _AdmRul(changes=0), lambda: calls.append(1))
    client.post("/api/admin/law-sync/refresh")
    assert calls == [1]


def test_index_failure_does_not_hide_sync_result(tmp_path):
    def broken():
        raise RuntimeError("index")

    client, _ = _setup(tmp_path, _AdmRul(), broken)
    res = client.post("/api/admin/law-sync/refresh")
    assert res.status_code == 200 and res.get_json()["status"] == "ok"


def test_sync_failure_returns_500(tmp_path):
    client, _ = _setup(tmp_path, _AdmRul(fail=True))
    res = client.post("/api/admin/law-sync/refresh")
    assert res.status_code == 500 and "admrul" in res.get_json()["error"]


@pytest.mark.parametrize(
    "errors,http,status", [(2, 500, "error"), (1, 200, "partial"), (0, 200, "ok")]
)
def test_fetch_failures_are_reported(tmp_path, errors, http, status):
    """예외 없이 받지 못한 항목만 집계된 경우에도 성공으로 보이면 안 된다."""
    admrul = _AdmRul()
    admrul.sync_all = lambda allow_html_fallback=True: {
        "total_checked": 2, "changes_detected": 0, "errors": errors, "details": [],
    }
    client, _ = _setup(tmp_path, admrul)
    res = client.post("/api/admin/law-sync/refresh")
    assert (res.status_code, res.get_json()["status"]) == (http, status)


def test_refresh_while_running_returns_409(tmp_path):
    client, updater = _setup(tmp_path, _AdmRul())
    with updater._run_lock:
        assert client.post("/api/admin/law-sync/refresh").status_code == 409


def test_server_registers_routes_without_starting_scheduler():
    """로그인 확인은 test_admin_auth_coverage.py가 모든 관리자 주소에서 검사한다."""
    import web_server

    web_server.app.config["TESTING"] = True
    with web_server.app.test_client() as client:
        data = client.get("/api/admin/law-sync/status").get_json()
    assert data["enabled"] is False and data["running"] is False
    assert lau.get_auto_updater() is None
