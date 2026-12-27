import hashlib
import json
import logging
import time
from typing import Optional
import redis.asyncio as aioredis
from datetime import datetime, timezone

from models.schemas import AnalysisJob, ArgumentAnalysis

logger = logging.getLogger(__name__)

MAX_MEMORY_CACHE_ENTRIES = 500

def compute_argument_cache_key(argument: str, mode: str = "standard") -> str:
    normalized = " ".join(argument.strip().lower().split())
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return f"cache:analysis:v1:{mode}:{digest}"

class JobQueue:
    def __init__(self, redis_url: str):
        self.redis_url = redis_url
        self.redis = None
        self.in_memory_store = {}
        self.in_memory_cache: dict[str, tuple[float, str]] = {}

    async def connect(self):
        try:
            self.redis = await aioredis.from_url(self.redis_url, decode_responses=True)
            await self.redis.ping()
        except Exception as e:
            logger.warning(f"Redis unavailable \u2014 using in-memory job store. Error: {str(e)}")
            self.redis = None

    async def close(self):
        if self.redis:
            await self.redis.close()

    async def get_cached_result(self, cache_key: str) -> Optional[ArgumentAnalysis]:
        data = None
        if self.redis:
            try:
                data = await self.redis.get(cache_key)
            except Exception:
                pass

        if data is None:
            entry = self.in_memory_cache.get(cache_key)
            if entry:
                expires_at, payload = entry
                if expires_at == 0.0 or expires_at > time.monotonic():
                    data = payload
                else:
                    self.in_memory_cache.pop(cache_key, None)

        if data:
            try:
                return ArgumentAnalysis.model_validate_json(data)
            except Exception:
                return None
        return None

    async def set_cached_result(self, cache_key: str, result: ArgumentAnalysis, ttl_seconds: int = 86400) -> None:
        payload = result.model_dump_json()
        if self.redis:
            try:
                if ttl_seconds > 0:
                    await self.redis.setex(cache_key, ttl_seconds, payload)
                else:
                    await self.redis.set(cache_key, payload)
                return
            except Exception:
                pass

        if len(self.in_memory_cache) >= MAX_MEMORY_CACHE_ENTRIES:
            oldest_key = next(iter(self.in_memory_cache))
            self.in_memory_cache.pop(oldest_key, None)
        expires_at = (time.monotonic() + ttl_seconds) if ttl_seconds > 0 else 0.0
        self.in_memory_cache[cache_key] = (expires_at, payload)

    async def create_job(self, job: AnalysisJob) -> str:
        if self.redis:
            try:
                await self.redis.setex(f"job:{job.job_id}", 43200, job.model_dump_json())
                return job.job_id
            except Exception:
                pass
        
        self.in_memory_store[job.job_id] = job.model_dump_json()
        return job.job_id

    async def get_job(self, job_id: str) -> Optional[AnalysisJob]:
        data = None
        if self.redis:
            try:
                data = await self.redis.get(f"job:{job_id}")
            except Exception:
                pass
        
        if data is None:
            data = self.in_memory_store.get(job_id)
            
        if data:
            return AnalysisJob.model_validate_json(data)
        return None

    async def update_job(self, job_id: str, **kwargs) -> None:
        job = await self.get_job(job_id)
        if not job:
            return
            
        job_dict = job.model_dump()
        for k, v in kwargs.items():
            job_dict[k] = v
        job_dict['updated_at'] = datetime.now(timezone.utc)
        
        updated_job = AnalysisJob.model_validate(job_dict)
        
        if self.redis:
            try:
                await self.redis.setex(f"job:{job_id}", 43200, updated_job.model_dump_json())
                return
            except Exception:
                pass
                
        self.in_memory_store[job_id] = updated_job.model_dump_json()

    async def set_result(self, job_id: str, result: ArgumentAnalysis) -> None:
        await self.update_job(
            job_id,
            status="complete",
            result=result.model_dump(),
            current_step=3,
            current_step_label="Complete"
        )
