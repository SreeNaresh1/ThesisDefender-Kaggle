from fastapi import APIRouter, Request, BackgroundTasks, HTTPException, Header
import uuid
from datetime import datetime, timezone
from typing import Optional

from config import settings
from models.schemas import AnalysisRequest, AnalysisJob
from agents.pipeline import run_analysis
from jobs.queue import compute_argument_cache_key
from services.model_client import create_byok_client
from security.guards import (
    sanitize_argument,
    validate_argument,
    ArgumentRejected,
)

router = APIRouter()

@router.post("")
async def start_analysis(
    req: AnalysisRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    x_model_provider: Optional[str] = Header(default=None, alias="X-Model-Provider"),
    x_model_name: Optional[str] = Header(default=None, alias="X-Model-Name"),
):
    # -----------------------------------------------------------------------
    # Security Layer 1 & 2 — Sanitize input, validate, detect injection
    # Pydantic already enforced min_length=2, max_length=3000 on AnalysisRequest.
    # sanitize_argument() strips control chars and collapses excess blank lines.
    # validate_argument() re-checks length after sanitization, verifies printability,
    # and detects prompt injection patterns — raises ArgumentRejected if unsafe.
    # -----------------------------------------------------------------------
    clean_argument = sanitize_argument(req.argument)

    try:
        validate_argument(clean_argument)
    except ArgumentRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    is_byok = bool(x_api_key and x_api_key.strip())
    model_client = request.app.state.model_client
    if is_byok:
        if not x_model_provider or not x_model_provider.strip():
            raise HTTPException(
                status_code=400,
                detail="X-Model-Provider header is required when providing X-API-Key (gemini, groq, or openrouter).",
            )
        try:
            # Per-request client — key is never logged or persisted in Redis/jobs
            model_client = create_byok_client(
                provider=x_model_provider,
                api_key=x_api_key,
                model_name=x_model_name,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    job_id = str(uuid.uuid4())
    queue = request.app.state.job_queue
    cache_key: Optional[str] = None

    if settings.CACHE_ENABLED and not is_byok and hasattr(queue, "get_cached_result"):
        mode = "eco" if settings.ECO_MODE else ("adk" if settings.USE_ADK else "standard")
        cache_key = compute_argument_cache_key(clean_argument, mode=mode)
        cached = await queue.get_cached_result(cache_key)
        if cached is not None:
            now = datetime.now(timezone.utc)
            cached_result = cached.model_copy(update={
                "job_id": job_id,
                "original_argument": clean_argument,
                "total_llm_calls": 0,
                "processing_time_ms": 0,
                "analysis_timestamp": now,
            })
            job = AnalysisJob(
                job_id=job_id,
                status="complete",
                current_step=4,
                current_step_label="Complete (cached)",
                result=cached_result,
                created_at=now,
                updated_at=now,
            )
            await queue.create_job(job)
            return {"job_id": job_id, "status": "complete", "cached": True, "message": "Analysis loaded from cache"}

    now = datetime.now(timezone.utc)
    job = AnalysisJob(
        job_id=job_id,
        status="pending",
        current_step=1,
        current_step_label="Queued...",
        created_at=now,
        updated_at=now,
    )
    
    await queue.create_job(job)
    
    background_tasks.add_task(
        run_analysis,
        job_id=job_id,
        argument=clean_argument,   # sanitized text passed to pipeline
        model_client=model_client,
        foundry_client=None,
        queue=queue,
        cache_key=cache_key,
        cache_ttl_seconds=settings.CACHE_TTL_SECONDS,
    )
    
    return {"job_id": job_id, "status": "pending", "message": "Analysis started"}

@router.get("/status/{job_id}")
async def get_analysis_status(job_id: str, request: Request):
    queue = request.app.state.job_queue
    job = await queue.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job

@router.get("/result/{job_id}")
async def get_analysis_result(job_id: str, request: Request):
    queue = request.app.state.job_queue
    job = await queue.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
        
    if job.status == "complete":
        return job.result
    elif job.status == "failed":
        raise HTTPException(status_code=500, detail=job.error_message or "Job failed")
    else:
        return JSONResponse(status_code=202, content={"message": "Still processing"})

from fastapi.responses import JSONResponse
