"""Importing every model here lets Alembic see all tables."""

from app.models.base import Base
from app.models.conversation import Conversation
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.evaluation import EvaluationResult, EvaluationRun
from app.models.message import Message
from app.models.message_citation import MessageCitation
from app.models.processing_job import ProcessingJob
from app.models.refresh_token import RefreshToken
from app.models.study_material import StudyItem, StudyMaterial, StudyMaterialDocument
from app.models.user import User

__all__ = [
    "Base",
    "Conversation",
    "Document",
    "DocumentChunk",
    "EvaluationResult",
    "EvaluationRun",
    "Message",
    "MessageCitation",
    "ProcessingJob",
    "RefreshToken",
    "StudyItem",
    "StudyMaterial",
    "StudyMaterialDocument",
    "User",
]
