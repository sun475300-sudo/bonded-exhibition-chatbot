"""지정한 프록시에서 온 요청만 X-Forwarded-For를 믿는지 확인한다."""

import socket

import pytest
from flask import Flask, request

from src import trusted_proxy
from src.trusted_proxy import TrustedProxyFix


@pytest.fixture
def seen_address():
    app = Flask(__name__)
    app.add_url_rule("/", "ip", lambda: request.remote_addr)

    def ask(proxies, peer, forwarded):
        app.wsgi_app = TrustedProxyFix(Flask.wsgi_app.__get__(app), proxies)
        return app.test_client().get(
            "/", environ_base={"REMOTE_ADDR": peer}, headers={"X-Forwarded-For": forwarded}
        ).text

    return ask


def test_uses_visitor_address_behind_trusted_proxy(seen_address):
    assert seen_address(["127.0.0.1"], "127.0.0.1", "203.0.113.7") == "203.0.113.7"


def test_ignores_header_from_other_clients(seen_address):
    assert seen_address(["127.0.0.1"], "198.51.100.9", "203.0.113.7") == "198.51.100.9"


def test_forged_part_of_header_is_ignored(seen_address):
    """nginx는 실제 주소를 맨 뒤에 붙이므로 앞쪽의 꾸민 값은 쓰지 않는다."""
    assert seen_address(["127.0.0.1"], "127.0.0.1", "1.1.1.1, 203.0.113.7") == "203.0.113.7"


def test_proxy_that_starts_later_is_found(monkeypatch):
    found = []

    def getaddrinfo(name, _port):
        if not found:
            raise socket.gaierror("not yet")
        return [(None, None, None, "", (found[0], 0))]

    now = [0.0]
    monkeypatch.setattr(trusted_proxy.socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(trusted_proxy.time, "monotonic", lambda: now[0])
    fix = TrustedProxyFix(None, ["nginx"])
    assert fix._trusted_addresses() == frozenset()
    found.append("172.18.0.5")
    now[0] = trusted_proxy.RESOLVE_INTERVAL + 1
    assert fix._trusted_addresses() == {"172.18.0.5"}
