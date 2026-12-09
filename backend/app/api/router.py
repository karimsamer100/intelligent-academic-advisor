from fastapi import APIRouter

from app.api.routes import chat, health, rag, student

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(rag.router)
api_router.include_router(chat.router)
api_router.include_router(student.router)
