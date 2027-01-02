"""피드백 API 엔드포인트."""

from fastapi import APIRouter, Request
from app.models.feedback import FeedbackRequest, FeedbackResponse
from app.models.common import APIResponse

import structlog

log = structlog.get_logger(__name__)

router = APIRouter(tags=["feedback"])


@router.post("/feedback", response_model=APIResponse[FeedbackResponse])
async def submit_feedback(req: FeedbackRequest, request: Request) -> APIResponse[FeedbackResponse]:
    feedback_id = await request.app.state.feedback_repo.save_feedback(
        req.query_id, req.rating, req.comment
    )
    return APIResponse(
        success=True,
        data=FeedbackResponse(feedback_id=feedback_id, message="피드백이 접수되었습니다."),
    )
