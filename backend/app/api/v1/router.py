from fastapi import APIRouter

from app.api.v1 import auth, chat, documents, evaluation, learning, search, users

router = APIRouter(prefix="/api/v1")
router.include_router(auth.router)
router.include_router(users.router)
router.include_router(documents.router)
router.include_router(search.router)
router.include_router(chat.router)
router.include_router(learning.router)
router.include_router(evaluation.router)
