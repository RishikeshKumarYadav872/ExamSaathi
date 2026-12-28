from fastapi import APIRouter

from app.api.v1 import auth, chat, documents, search, users

router = APIRouter(prefix="/api/v1")
router.include_router(auth.router)
router.include_router(users.router)
router.include_router(documents.router)
router.include_router(search.router)
router.include_router(chat.router)
