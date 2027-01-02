"""통계 Admin API."""

from fastapi import APIRouter, Request
from app.models.common import APIResponse

import structlog

log = structlog.get_logger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/stats", response_model=APIResponse[dict])
async def get_stats(request: Request) -> APIResponse[dict]:
    """저장된 질문과 평가의 통계."""
    return APIResponse(
        success=True,
        data={
            "chat": await request.app.state.chat_log_repo.get_stats(),
            "feedback": await request.app.state.feedback_repo.get_stats(),
        },
    )
