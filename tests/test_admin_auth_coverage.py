"""관리자 API 주소가 모두 로그인 확인을 거치는지 검사한다.

새 관리자 주소를 추가하면서 @jwt_auth.require_auth()를 빠뜨리면 여기서 실패한다.
"""

import re

import pytest

from web_server import app, jwt_auth


def _admin_endpoints():
    found = []
    for rule in app.url_map.iter_rules():
        if rule.rule.startswith("/api/admin/") or rule.rule == "/api/faq/reload":
            for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
                found.append((method, re.sub(r"<[^>]+>", "1", rule.rule)))
    return sorted(set(found))


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("ADMIN_AUTH_DISABLED", raising=False)
    monkeypatch.delenv("TESTING", raising=False)
    monkeypatch.setitem(app.config, "TESTING", True)
    monkeypatch.setitem(app.config, "AUTH_TESTING", True)
    with app.test_client() as c:
        yield c


def test_admin_endpoints_are_found():
    assert len(_admin_endpoints()) > 50


@pytest.mark.parametrize("method,path", _admin_endpoints())
def test_requires_login(client, method, path):
    assert client.open(path, method=method).status_code == 401


def test_invalid_token_is_rejected(client):
    res = client.get(
        "/api/admin/health/detailed", headers={"Authorization": "Bearer invalid"}
    )
    assert res.status_code == 401


def test_logged_in_admin_can_access(client):
    headers = {"Authorization": f"Bearer {jwt_auth.generate_token('admin')}"}
    for path in ("/api/admin/health/detailed", "/api/admin/health/components"):
        assert client.get(path, headers=headers).status_code == 200


FASTAPI_ADMIN = [
    ("GET", "/api/v1/admin/faq"),
    ("GET", "/api/v1/admin/faq/A"),
    ("POST", "/api/v1/admin/faq/reload"),
    ("POST", "/api/v1/admin/matching/reload-weights"),
    ("GET", "/api/v1/admin/matching/explain?query=test"),
    ("GET", "/api/v1/admin/stats"),
]


@pytest.fixture(scope="module")
def fastapi_client():
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.mark.parametrize("method,path", FASTAPI_ADMIN)
def test_fastapi_requires_login(fastapi_client, method, path):
    assert fastapi_client.request(method, path).status_code == 401


@pytest.mark.parametrize("path", ["/api/v1/admin/faq", "/api/v1/admin/stats"])
def test_fastapi_logged_in_admin_can_access(fastapi_client, path):
    headers = {"Authorization": f"Bearer {jwt_auth.generate_token('admin')}"}
    assert fastapi_client.get(path, headers=headers).status_code == 200
    assert fastapi_client.get("/api/v1/health").status_code == 200
