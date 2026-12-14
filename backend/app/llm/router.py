"""FastAPI router for POST /api/chat."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.context import AppContext
from app.llm.chat import handle_chat


class ChatRequest(BaseModel):
    """Request body for POST /api/chat."""

    message: str


def create_chat_router(ctx: AppContext) -> APIRouter:
    """Create the chat router bound to the app context."""
    router = APIRouter(prefix="/api")

    @router.post("/chat")
    async def chat(request: ChatRequest) -> dict:
        """Send a message to the AI assistant and get its response and actions."""
        return await handle_chat(ctx, request.message)

    return router
