"""채팅 API 엔드포인트."""

import uuid
from fastapi import APIRouter, Request
from app.models.chat import ChatRequest, ChatResponse
from app.models.common import APIResponse

import structlog

log = structlog.get_logger(__name__)

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=APIResponse[ChatResponse])
async def chat(req_body: ChatRequest, request: Request) -> APIResponse[ChatResponse]:
    chat_service = request.app.state.chat_service
    request_id = request.headers.get("X-Request-Id", str(uuid.uuid4()))
    result = await chat_service.process(req_body, request_id=request_id)
    try:
        await request.app.state.chat_log_repo.log_query(
            req_body.query,
            category=result.intent.primary_category.value,
            faq_id=result.matched_faq.faq_id if result.matched_faq else None,
            is_escalation=result.escalation.should_escalate,
            response_preview=result.response,
        )
    except Exception:  # 기록에 실패해도 답은 돌려준다
        log.exception("chat_log_failed", request_id=request_id)
    return APIResponse(success=True, data=result)
