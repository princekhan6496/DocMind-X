"""QA routes — evidence-grounded question answering."""
from __future__ import annotations
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import get_current_active_user
from app.ml.qa_service import qa_service
from app.schemas.document import QARequest, QAResponse

router = APIRouter(prefix="/qa", tags=["Question Answering"])


@router.post("", response_model=QAResponse)
async def ask_question(
    request: QARequest,
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Answer a natural language question grounded in uploaded documents."""
    return await qa_service.answer(request, user_id=user["sub"], db=db)
