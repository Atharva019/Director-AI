"""
Scene-analysis router – upload an image, run AI analysis, and manage results.
"""

import asyncio
import base64
from io import BytesIO
from PIL import Image
from starlette.concurrency import run_in_threadpool
import logging
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from auth.middleware import get_current_user
from db.database import get_db
from models.analysis import SceneAnalysis
from models.user import User
from schemas.analysis import SceneAnalysisResponse
from services.image_service import ImageService
from services.scene_analyzer import SceneAnalyzer
from services.project_service import ProjectService
from services import quota_service

logger = logging.getLogger(__name__)

ANALYSIS_TIMEOUT = 90

router = APIRouter(tags=["Analysis"])

_image_svc = ImageService()
_analyzer = SceneAnalyzer()
_project_svc = ProjectService()


def _thumbnail(image_bytes: bytes) -> str:
    with Image.open(BytesIO(image_bytes)) as image:
        image.thumbnail((320, 320))
        buffer = BytesIO()
        image.convert("RGB").save(buffer, format="JPEG", quality=75)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


@router.post(
    "/analyze",
    response_model=SceneAnalysisResponse,
    status_code=status.HTTP_201_CREATED,
)
async def analyze_image(
    file: UploadFile = File(..., description="Film still or reference image (JPEG/PNG/WebP)"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SceneAnalysisResponse:
    """
    Upload an image and run an AI-powered cinematography analysis.

    The vision model uses validated image bytes even during a storage outage.
    """
    # 0. Check quota BEFORE spending an upload or an AI call the user isn't
    #    entitled to.
    await quota_service.enforce_analysis_quota(db, current_user)

    # 1. Save and validate the upload
    try:
        image_path, image_bytes = await _image_svc.save_upload(file)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        logger.error("Storage service error during upload: %s", exc, exc_info=True)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            detail="Could not save the image. Please try again later.",
        )

    # 2. The model uses the processed bytes independently of the image URL.
    try:
        result = await asyncio.wait_for(_analyzer.analyze(image_bytes), timeout=ANALYSIS_TIMEOUT)
    except asyncio.TimeoutError as exc:
        logger.warning("Vision analysis timed out after %ss", ANALYSIS_TIMEOUT)
        raise HTTPException(
            status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Scene analysis timed out. Your quota was not used. Please try again.",
        ) from exc
    except Exception as exc:
        logger.error("AI service error during analysis: %s", exc, exc_info=True)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            detail="The vision service is unavailable. Your quota was not used. Please try again later.",
        )

    result["thumbnail"] = await run_in_threadpool(_thumbnail, image_bytes)

    # 3. Persist the analysis
    confidence = result.pop("confidence_score", 0.0)
    model_used = result.pop("model_used", "")

    analysis = SceneAnalysis(
        user_id=current_user.id,
        image_path=image_path,
        analysis_result=result,
        model_used=model_used,
        confidence_score=confidence,
    )
    db.add(analysis)
    await db.flush()
    await db.refresh(analysis)

    return SceneAnalysisResponse.model_validate(analysis)


@router.get("/analyses", response_model=List[SceneAnalysisResponse])
async def list_analyses(
    scene_id: Optional[uuid.UUID] = None,
    limit: Optional[int] = Query(None, ge=1),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[SceneAnalysisResponse]:
    """List all analyses created by the current user. Can be filtered by scene."""
    stmt = select(SceneAnalysis).where(SceneAnalysis.user_id == current_user.id).options(selectinload(SceneAnalysis.scene))
    if scene_id:
        stmt = stmt.where(SceneAnalysis.scene_id == scene_id)
    
    stmt = stmt.order_by(SceneAnalysis.created_at.desc()).limit(limit)
    result = await db.execute(stmt)
    analyses = result.scalars().all()
    return [SceneAnalysisResponse.model_validate(a) for a in analyses]


@router.get("/analyses/{analysis_id}", response_model=SceneAnalysisResponse)
async def get_analysis(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SceneAnalysisResponse:
    """Retrieve a single analysis by ID (must belong to the current user)."""
    result = await db.execute(
        select(SceneAnalysis)
        .where(
            SceneAnalysis.id == analysis_id,
            SceneAnalysis.user_id == current_user.id,
        )
        .options(selectinload(SceneAnalysis.scene))
    )
    analysis = result.scalar_one_or_none()
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Analysis not found.")
    return SceneAnalysisResponse.model_validate(analysis)


@router.post(
    "/analyses/{analysis_id}/attach/{scene_id}",
    response_model=SceneAnalysisResponse,
)
async def attach_analysis_to_scene(
    analysis_id: uuid.UUID,
    scene_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SceneAnalysisResponse:
    """
    Attach an existing analysis to a scene.

    Verifies that:
    - The analysis belongs to the current user.
    - The target scene belongs to a project owned by the current user.
    """
    # Verify analysis ownership
    result = await db.execute(
        select(SceneAnalysis)
        .where(
            SceneAnalysis.id == analysis_id,
            SceneAnalysis.user_id == current_user.id,
        )
        .options(selectinload(SceneAnalysis.scene))
    )
    analysis = result.scalar_one_or_none()
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Analysis not found.")

    # Verify scene ownership
    await _project_svc.verify_scene_ownership(db, scene_id, current_user)

    # Attach
    analysis.scene_id = scene_id
    await db.commit()

    # Re-fetch with selectinload so relationship is available for Pydantic serialization
    result = await db.execute(
        select(SceneAnalysis)
        .where(SceneAnalysis.id == analysis_id)
        .options(selectinload(SceneAnalysis.scene))
    )
    analysis = result.scalar_one()

    return SceneAnalysisResponse.model_validate(analysis)
