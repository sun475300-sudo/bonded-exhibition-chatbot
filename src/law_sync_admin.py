"""법령·행정규칙 동기화 관리자 주소.

  - ``GET /api/admin/law-sync/status``: 마지막 동기화 시각과 결과
  - ``POST /api/admin/law-sync/refresh``: 지금 한 번 동기화

자동 업데이터(:func:`~src.law_auto_updater.start_auto_updater`)가 실행 중이면
그 인스턴스를, 아니면 ``updater`` 로 받은 인스턴스를 사용한다.
"""

from __future__ import annotations

import logging
from typing import Callable, Optional

from flask import jsonify

from src.law_auto_updater import LawAutoUpdater, get_auto_updater

logger = logging.getLogger(__name__)


def register_law_sync_routes(
    app,
    *,
    auth_required: Callable,
    updater: LawAutoUpdater,
    on_synced: Optional[Callable[[], object]] = None,
) -> None:
    """Flask ``app`` 에 동기화 관리 주소를 등록한다.

    Parameters
    ----------
    auth_required : 다른 관리자 주소와 같은 로그인 확인 데코레이터.
    updater : 자동 업데이터가 꺼져 있을 때 사용할 인스턴스.
    on_synced : 동기화가 끝날 때마다 호출한다. 처음 받아 온 내용은 '변경'으로
        세지 않으므로, 변경 수와 관계없이 호출해야 답변에 반영된다.
    """

    @app.route("/api/admin/law-sync/status", methods=["GET"])
    @auth_required
    def admin_law_sync_status():
        return jsonify((get_auto_updater() or updater).status())

    @app.route("/api/admin/law-sync/refresh", methods=["POST"])
    @auth_required
    def admin_law_sync_refresh():
        result = (get_auto_updater() or updater).run_once()
        if result["status"] == "skipped_locked":
            return jsonify({"error": "이미 동기화가 진행 중입니다."}), 409
        if on_synced is not None:
            try:
                on_synced()
            except Exception:
                logger.exception("동기화 후 검색 색인 갱신 실패")
        return jsonify(result), 500 if result["status"] == "error" else 200
