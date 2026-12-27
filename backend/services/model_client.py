import json
import asyncio
import logging
import re
import time
from typing import Optional
from openai import AsyncOpenAI
from google import genai
import os

from config import settings

logger = logging.getLogger(__name__)

BYOK_PROVIDERS = {"gemini", "groq", "openrouter"}

DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "github": "gpt-4o-mini",
    "gemini": "gemini-2.5-flash-lite",
    "groq": "openai/gpt-oss-120b",
    "openrouter": "google/gemini-2.5-flash-lite",
    "cloudflare": "@cf/meta/llama-3.1-8b-instruct",
}

# Smart per-agent defaults: conserve scarce/large models for Judge
ROLE_DEFAULT_MODELS = {
    "groq": {
        "orchestrator": "openai/gpt-oss-20b",
        "defense": "openai/gpt-oss-20b",
        "prosecutor": "openai/gpt-oss-20b",
        "judge": "openai/gpt-oss-120b",
    },
    "github": {
        "orchestrator": "gpt-4o-mini",
        "defense": "gpt-4o-mini",
        "prosecutor": "gpt-4o-mini",
        "judge": "gpt-4o-mini",
    },
}

_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9._:/@-]+$")

class ModelError(Exception):
    def __init__(self, message: str, provider: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code

def _sanitize_error_message(error: Exception, api_key: str) -> str:
    msg = str(error)
    if api_key and api_key in msg:
        msg = msg.replace(api_key, "[REDACTED]")
    return msg

def _extract_status_code(error: Exception) -> Optional[int]:
    status_code = getattr(error, "status_code", None)
    if isinstance(status_code, int):
        return status_code
    code = getattr(error, "code", None)
    if isinstance(code, int):
        return code
    return None

def _is_rate_limit_error(error: Exception, status_code: Optional[int]) -> bool:
    if status_code == 429:
        return True
    msg_lower = str(error).lower()
    return any(tok in msg_lower for tok in ("rate limit", "rate_limit", "too many requests", "resource_exhausted", "quota"))

def _is_daily_quota_error(error: Exception) -> bool:
    msg_lower = str(error).lower()
    return any(tok in msg_lower for tok in ("daily", "per day", "insufficient_quota", "exceeded your current quota", "quota exceeded"))

def _is_non_retryable(error: Exception, status_code: Optional[int]) -> bool:
    if status_code in (400, 401, 403, 404):
        return True
    msg_lower = str(error).lower()
    if any(tok in msg_lower for tok in (
        "invalid api key",
        "invalid_api_key",
        "api key not valid",
        "incorrect api key",
        "authentication",
        "unauthorized",
        "permission denied",
        "insufficient_quota",
        "exceeded your current quota",
    )):
        return True
    return False

def _friendly_error(error: Exception, provider: str, api_key: str, status_code: Optional[int]) -> str:
    msg_lower = str(error).lower()
    if status_code in (401, 403) or any(tok in msg_lower for tok in ("invalid api key", "invalid_api_key", "api key not valid", "incorrect api key", "unauthorized", "permission denied")):
        return f"Invalid or unauthorized API key for {provider}. Please check your key and try again."
    if _is_rate_limit_error(error, status_code):
        return f"Rate limit or quota exceeded for {provider}. Wait a moment, try another model, or use your own API key."
    if status_code == 404:
        return f"Model not found on {provider}. Check the model name and try again."
    return _sanitize_error_message(error, api_key)

def _resolve_role_model(provider: str, base_model: str, role: Optional[str], allow_settings_override: bool = True) -> str:
    if not role:
        return base_model
    role_key = role.strip().lower()
    if allow_settings_override:
        override_attr = f"MODEL_NAME_{role_key.upper()}"
        override = getattr(settings, override_attr, None)
        if override and override.strip():
            return override.strip()
    role_defaults = ROLE_DEFAULT_MODELS.get(provider)
    if role_defaults and role_key in role_defaults:
        return role_defaults[role_key]
    return base_model

class ModelClient:
    def __init__(
        self,
        provider: str,
        api_key: str,
        model_name: Optional[str] = None,
        use_settings_model: bool = True,
        is_byok: bool = False,
        fail_fast_on_rate_limit: bool = False,
        cloudflare_account_id: Optional[str] = None,
    ):
        self.provider = provider
        self.api_key = api_key
        self._is_byok = is_byok
        self._fail_fast_on_rate_limit = fail_fast_on_rate_limit or is_byok
        self._use_settings_role_overrides = use_settings_model

        resolved_model = (
            model_name
            or (settings.MODEL_NAME if use_settings_model else None)
            or DEFAULT_MODELS.get(self.provider)
        )

        if self.provider == "openai":
            self.client = AsyncOpenAI(api_key=api_key)
            self.model_name = resolved_model or "gpt-4o-mini"
        elif self.provider == "github":
            self.client = AsyncOpenAI(
                base_url="https://models.inference.ai.azure.com",
                api_key=api_key,
            )
            self.model_name = resolved_model or "gpt-4o-mini"
        elif self.provider == "groq":
            self.client = AsyncOpenAI(
                base_url="https://api.groq.com/openai/v1",
                api_key=api_key,
            )
            self.model_name = resolved_model or "openai/gpt-oss-120b"
        elif self.provider == "cloudflare":
            account_id = (cloudflare_account_id or settings.CLOUDFLARE_ACCOUNT_ID or "").strip()
            if not account_id:
                raise ValueError("CLOUDFLARE_ACCOUNT_ID is required for Cloudflare Workers AI")
            self.client = AsyncOpenAI(
                base_url=f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1",
                api_key=api_key,
            )
            self.model_name = resolved_model or "@cf/meta/llama-3.1-8b-instruct"
        elif self.provider == "gemini":
            self.client = genai.Client(api_key=api_key)
            self.model_name = resolved_model or "gemini-2.5-flash-lite"
        elif self.provider == "openrouter":
            self.client = AsyncOpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=api_key,
            )
            self.model_name = resolved_model or "google/gemini-2.5-flash-lite"
        else:
            raise ValueError(f"Unknown provider: {self.provider}")

    def model_for_role(self, role: Optional[str] = None) -> str:
        return _resolve_role_model(
            provider=self.provider,
            base_model=self.model_name,
            role=role,
            allow_settings_override=self._use_settings_role_overrides,
        )

    def _strip_json_fences(self, text: str) -> str:
        text = text.strip()
        if text.startswith("```json"):
            text = text[7:]
        if text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        return text.strip()

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 500,
        json_mode: bool = False,
        role: Optional[str] = None,
    ) -> str:
        target_model = self.model_for_role(role)
        backoffs = [2, 5] if self._fail_fast_on_rate_limit else [2, 5, 10, 35, 60]
        for attempt in range(len(backoffs) + 1):
            try:
                if self.provider in ["openai", "github", "openrouter", "groq", "cloudflare"]:
                    messages = [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ]
                    kwargs = {
                        "model": target_model,
                        "messages": messages,
                        "temperature": temperature,
                        "max_tokens": max_tokens
                    }
                    if json_mode and self.provider in ["openai", "openrouter", "groq", "cloudflare"]:
                        kwargs["response_format"] = {"type": "json_object"}

                    response = await self.client.chat.completions.create(**kwargs)
                    return response.choices[0].message.content or ""

                elif self.provider == "gemini":
                    from google.genai import types
                    generation_config = types.GenerateContentConfig(
                        temperature=temperature,
                        max_output_tokens=max_tokens,
                        system_instruction=system_prompt,
                    )
                    if json_mode:
                        generation_config.response_mime_type = "application/json"

                    response = await self.client.aio.models.generate_content(
                        model=target_model,
                        contents=user_prompt,
                        config=generation_config
                    )
                    return response.text

            except Exception as e:
                status_code = _extract_status_code(e)
                is_rate_limit = _is_rate_limit_error(e, status_code)
                if _is_non_retryable(e, status_code) or (self._fail_fast_on_rate_limit and is_rate_limit) or attempt == len(backoffs):
                    raise ModelError(
                        _friendly_error(e, self.provider, self.api_key, status_code),
                        self.provider,
                        status_code=status_code,
                    )
                await asyncio.sleep(backoffs[attempt])

        raise ModelError("Max retries exceeded", self.provider)

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 500,
        role: Optional[str] = None,
    ) -> dict:
        max_attempts = 3
        last_cleaned = ""
        for attempt in range(max_attempts):
            text = await self.complete(system_prompt, user_prompt, temperature, max_tokens, json_mode=True, role=role)
            cleaned = self._strip_json_fences(text)
            last_cleaned = cleaned
            try:
                return json.loads(cleaned)
            except json.JSONDecodeError:
                if attempt == max_attempts - 1:
                    raise ModelError(f"Failed to parse JSON response: {cleaned}", self.provider)
                await asyncio.sleep(1)

class FallbackModelClient:
    """Routes requests across multiple configured providers with instant 429 failover and cooldown."""

    def __init__(self, clients: list[ModelClient], rate_limit_cooldown_s: int = 60, daily_quota_cooldown_s: int = 900):
        if not clients:
            raise ValueError("FallbackModelClient requires at least one ModelClient")
        self.clients = clients
        self.provider = clients[0].provider
        self.model_name = clients[0].model_name
        self.last_provider = clients[0].provider
        self._cooldowns: dict[str, float] = {}
        self._rate_limit_cooldown_s = rate_limit_cooldown_s
        self._daily_quota_cooldown_s = daily_quota_cooldown_s

    @property
    def available_providers(self) -> list[str]:
        return [c.provider for c in self.clients]

    def _ordered_clients(self) -> list[ModelClient]:
        now = time.monotonic()
        ready = [c for c in self.clients if self._cooldowns.get(c.provider, 0.0) <= now]
        if ready:
            return ready
        # All providers in cooldown — try the one expiring soonest
        return sorted(self.clients, key=lambda c: self._cooldowns.get(c.provider, 0.0))

    def _mark_cooldown(self, provider: str, error: Exception) -> None:
        duration = self._daily_quota_cooldown_s if _is_daily_quota_error(error) else self._rate_limit_cooldown_s
        self._cooldowns[provider] = time.monotonic() + duration
        logger.warning("[Fallback] Provider %s hit limit — cooling down for %ds", provider, duration)

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 500,
        json_mode: bool = False,
        role: Optional[str] = None,
    ) -> str:
        errors: list[str] = []
        last_status: Optional[int] = None
        for client in self._ordered_clients():
            try:
                result = await client.complete(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=json_mode,
                    role=role,
                )
                self.last_provider = client.provider
                return result
            except ModelError as exc:
                last_status = exc.status_code
                errors.append(f"{client.provider}: {exc}")
                if _is_rate_limit_error(exc, exc.status_code):
                    self._mark_cooldown(client.provider, exc)
                logger.warning("[Fallback] %s failed (%s) — trying next provider", client.provider, exc)
        raise ModelError(
            "All configured LLM providers failed (" + " | ".join(errors) + ")",
            self.provider,
            status_code=last_status,
        )

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 500,
        role: Optional[str] = None,
    ) -> dict:
        errors: list[str] = []
        last_status: Optional[int] = None
        for client in self._ordered_clients():
            try:
                result = await client.complete_json(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    role=role,
                )
                self.last_provider = client.provider
                return result
            except ModelError as exc:
                last_status = exc.status_code
                errors.append(f"{client.provider}: {exc}")
                if _is_rate_limit_error(exc, exc.status_code):
                    self._mark_cooldown(client.provider, exc)
                logger.warning("[Fallback] %s failed (%s) — trying next provider", client.provider, exc)
        raise ModelError(
            "All configured LLM providers failed (" + " | ".join(errors) + ")",
            self.provider,
            status_code=last_status,
        )

def _build_client_for_provider(provider: str, fail_fast: bool) -> ModelClient:
    key_map = {
        "github": settings.GITHUB_TOKEN,
        "openai": settings.OPENAI_API_KEY,
        "gemini": settings.GEMINI_API_KEY,
        "groq": settings.GROQ_API_KEY,
        "openrouter": settings.OPENROUTER_API_KEY,
        "cloudflare": settings.CLOUDFLARE_API_TOKEN,
    }
    key = key_map.get(provider)
    if not key:
        raise ValueError(f"Missing API key for provider {provider}")
    use_settings_model = provider == (settings.MODEL_PROVIDER or "").strip().lower()
    return ModelClient(
        provider=provider,
        api_key=key,
        use_settings_model=use_settings_model,
        fail_fast_on_rate_limit=fail_fast,
        cloudflare_account_id=settings.CLOUDFLARE_ACCOUNT_ID if provider == "cloudflare" else None,
    )

def create_byok_client(provider: str, api_key: str, model_name: Optional[str] = None) -> ModelClient:
    normalized_provider = (provider or "").strip().lower()
    if normalized_provider not in BYOK_PROVIDERS:
        allowed = ", ".join(sorted(BYOK_PROVIDERS))
        raise ValueError(f"Unsupported provider '{provider}'. Choose one of: {allowed}")

    cleaned_key = (api_key or "").strip()
    if not cleaned_key or len(cleaned_key) > 256 or any(ch.isspace() or ord(ch) < 32 for ch in cleaned_key):
        raise ValueError("Invalid API key format.")

    cleaned_model: Optional[str] = None
    if model_name and model_name.strip():
        candidate = model_name.strip()
        if len(candidate) > 120 or not _MODEL_NAME_RE.match(candidate):
            raise ValueError("Invalid model name format.")
        cleaned_model = candidate

    return ModelClient(
        provider=normalized_provider,
        api_key=cleaned_key,
        model_name=cleaned_model,
        use_settings_model=False,
        is_byok=True,
        fail_fast_on_rate_limit=True,
    )

def create_model_client():
    providers = settings.configured_providers()
    if not providers:
        raise ValueError("No LLM provider API key configured")

    if "gemini" in providers and settings.GEMINI_API_KEY:
        os.environ["GEMINI_API_KEY"] = settings.GEMINI_API_KEY
    elif not os.environ.get("GEMINI_API_KEY"):
        # ADK requires GEMINI_API_KEY to be set in the environment even if we use another provider
        os.environ["GEMINI_API_KEY"] = "dummy_adk_key"

    if len(providers) == 1:
        return _build_client_for_provider(providers[0], fail_fast=False)

    clients = [_build_client_for_provider(p, fail_fast=True) for p in providers]
    logger.info("[ModelClient] Configured fallback chain: %s", " -> ".join(providers))
    return FallbackModelClient(clients)
