from fastapi import APIRouter

from ai.chatbot import generate_chat_reply
from schemas.chatbot import ChatRequest, ChatResponse

router = APIRouter(tags=["AI"])


@router.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    return generate_chat_reply(request)