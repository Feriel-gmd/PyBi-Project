from fastapi import APIRouter, Depends, HTTPException
from starlette.concurrency import run_in_threadpool

from app.auth_scope import current_user_id

from .context import build_authorized_context
from .schemas import CopilotRequest
from .service import OllamaError, generate_reply

router = APIRouter(prefix="/api/v1/copilot", tags=["AI Copilot"])


@router.post("/chat")
async def chat(
    payload: CopilotRequest,
    user_id: str = Depends(current_user_id),
):
    try:
        context = await run_in_threadpool(
            build_authorized_context,
            user_id=user_id,
            project_id=payload.project_id,
            dataset_id=payload.dataset_id,
        )
        answer = await generate_reply(
            message=payload.message,
            history=[item.model_dump() for item in payload.history],
            context=context,
        )
        return {"reply": answer}
    except PermissionError:
        raise HTTPException(status_code=404, detail="Project or dataset not found.") from None
    except OllamaError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
