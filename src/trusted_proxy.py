"""nginx 뒤에서 실제 사용자 주소를 알아낸다.

nginx를 거치면 서버에는 모든 요청이 nginx 주소에서 온 것처럼 보인다.
X-Forwarded-For는 누구나 꾸며 보낼 수 있으므로, 지정한 프록시가 보낸 요청에서만 믿는다.
"""

import logging
import socket
import time

from werkzeug.middleware.proxy_fix import ProxyFix

logger = logging.getLogger(__name__)

RESOLVE_INTERVAL = 30  # Docker에서는 nginx가 나중에 켜지거나 주소가 바뀔 수 있다


class TrustedProxyFix:
    """proxies(주소나 호스트 이름)에서 온 요청에만 ProxyFix를 적용하는 WSGI 미들웨어."""

    def __init__(self, app, proxies):
        self.app = app
        self.proxies = proxies
        self._fixed_app = ProxyFix(app, x_for=1, x_proto=1)
        self._addresses = frozenset()
        self._resolved_at = None

    def _trusted_addresses(self):
        now = time.monotonic()
        if self._resolved_at is None or now - self._resolved_at > RESOLVE_INTERVAL:
            addresses = set()
            for name in self.proxies:
                try:
                    addresses.update(info[4][0] for info in socket.getaddrinfo(name, None))
                except OSError as e:
                    logger.warning(f"프록시 주소를 찾지 못했습니다: {name} ({e})")
            self._addresses = frozenset(addresses)
            self._resolved_at = now
        return self._addresses

    def __call__(self, environ, start_response):
        trusted = environ.get("REMOTE_ADDR") in self._trusted_addresses()
        return (self._fixed_app if trusted else self.app)(environ, start_response)
