from fastapi import APIRouter

from app.api.routes import advisor, auth, cases, chat, health, rag, sources, student

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(rag.router)
api_router.include_router(chat.router)
api_router.include_router(student.router)
api_router.include_router(sources.router)
api_router.include_router(cases.router)
api_router.include_router(advisor.router)
