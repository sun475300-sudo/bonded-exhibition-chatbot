from fastapi import APIRouter, Depends, Request

from app.api.v1.admin import faq, matching, stats
from app.core.errors import AuthError
from src.auth import JWTAuth


def require_admin(request: Request) -> None:
    """Flask 서버의 /api/auth/login이 발급한 토큰을 확인한다."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme != "Bearer" or JWTAuth().verify_token(token) is None:
        raise AuthError("관리자 로그인이 필요합니다.")


router = APIRouter(dependencies=[Depends(require_admin)])
router.include_router(faq.router)
router.include_router(matching.router)
router.include_router(stats.router)
