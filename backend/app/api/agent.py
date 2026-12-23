from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.agent.runner import run_agent_chat
from app.core.security import get_current_user
from app.database import get_db
from app.models import User
from app.schemas.agent import ChatRequest

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.post("/chat")
def chat(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    messages = [m.model_dump() for m in payload.messages]
    return StreamingResponse(
        run_agent_chat(db, current_user, messages),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
