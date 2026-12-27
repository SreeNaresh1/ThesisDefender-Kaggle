from pydantic_settings import BaseSettings
from pydantic import model_validator
from typing import Optional
import os

class Settings(BaseSettings):
    # Model provider (primary)
    MODEL_PROVIDER: str = "github"
    MODEL_NAME: Optional[str] = None
    GITHUB_TOKEN: Optional[str] = None
    OPENAI_API_KEY: Optional[str] = None
    GEMINI_API_KEY: Optional[str] = None
    GROQ_API_KEY: Optional[str] = None
    OPENROUTER_API_KEY: Optional[str] = None
    CLOUDFLARE_ACCOUNT_ID: Optional[str] = None
    CLOUDFLARE_API_TOKEN: Optional[str] = None

    # Multi-provider fallback order (comma-separated, e.g. "groq,gemini,github,openrouter,cloudflare").
    # When unset, all providers with configured API keys are added automatically (primary first).
    FALLBACK_PROVIDERS: Optional[str] = None

    # Optional per-agent model overrides (saves high-quota models for extraction, best for Judge)
    MODEL_NAME_ORCHESTRATOR: Optional[str] = None
    MODEL_NAME_DEFENSE: Optional[str] = None
    MODEL_NAME_PROSECUTOR: Optional[str] = None
    MODEL_NAME_JUDGE: Optional[str] = None

    # Eco mode: true = 2-call pipeline (Structure+Defense+Attack, then independent Judge)
    ECO_MODE: bool = False

    # Result cache (normalized argument hash -> Redis / in-memory)
    CACHE_ENABLED: bool = True
    CACHE_TTL_SECONDS: int = 86400

    # Azure Foundry IQ
    AZURE_SEARCH_ENDPOINT: Optional[str] = None
    AZURE_SEARCH_KEY: Optional[str] = None
    AZURE_SEARCH_INDEX_NAME: str = "thesisdefender-index"

    # Infrastructure
    REDIS_URL: str = "redis://localhost:6379"
    UNPAYWALL_EMAIL: Optional[str] = None

    # ADK integration — set USE_ADK=true to route through Google ADK SequentialAgent.
    # Defaults to False: original pipeline.py logic runs unchanged.
    USE_ADK: bool = False

    # MCP Server integration (Phase 2)
    # URL of the running FastMCP SSE server started by mcp_server/run_server.py.
    # Agents degrade gracefully to no enrichment if the server is unreachable.
    MCP_SERVER_URL: str = "http://localhost:8001/sse"
    MCP_PORT: int = 8001

    def configured_providers(self) -> list[str]:
        """Return ordered list of unique providers that have credentials configured."""
        has_key = {
            "github": bool(self.GITHUB_TOKEN),
            "openai": bool(self.OPENAI_API_KEY),
            "gemini": bool(self.GEMINI_API_KEY),
            "groq": bool(self.GROQ_API_KEY),
            "openrouter": bool(self.OPENROUTER_API_KEY),
            "cloudflare": bool(self.CLOUDFLARE_ACCOUNT_ID and self.CLOUDFLARE_API_TOKEN),
        }
        order: list[str] = []
        primary = (self.MODEL_PROVIDER or "").strip().lower()
        if primary and has_key.get(primary):
            order.append(primary)

        if self.FALLBACK_PROVIDERS:
            candidates = [p.strip().lower() for p in self.FALLBACK_PROVIDERS.split(",") if p.strip()]
        else:
            candidates = ["groq", "gemini", "github", "openrouter", "cloudflare", "openai"]

        for p in candidates:
            if p not in order and has_key.get(p):
                order.append(p)
        return order

    @model_validator(mode="after")
    def validate_api_keys(self) -> 'Settings':
        if self.configured_providers():
            return self
        if self.MODEL_PROVIDER == "github" and not self.GITHUB_TOKEN:
            raise ValueError("GITHUB_TOKEN is required when MODEL_PROVIDER is 'github'")
        elif self.MODEL_PROVIDER == "openai" and not self.OPENAI_API_KEY:
            raise ValueError("OPENAI_API_KEY is required when MODEL_PROVIDER is 'openai'")
        elif self.MODEL_PROVIDER == "gemini" and not self.GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY is required when MODEL_PROVIDER is 'gemini'")
        elif self.MODEL_PROVIDER == "groq" and not self.GROQ_API_KEY:
            raise ValueError("GROQ_API_KEY is required when MODEL_PROVIDER is 'groq'")
        elif self.MODEL_PROVIDER == "openrouter" and not self.OPENROUTER_API_KEY:
            raise ValueError("OPENROUTER_API_KEY is required when MODEL_PROVIDER is 'openrouter'")
        elif self.MODEL_PROVIDER == "cloudflare" and not (self.CLOUDFLARE_ACCOUNT_ID and self.CLOUDFLARE_API_TOKEN):
            raise ValueError("CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN are required when MODEL_PROVIDER is 'cloudflare'")
        raise ValueError("At least one LLM provider API key must be configured.")

    class Config:
        env_file = os.path.join(os.path.dirname(__file__), ".env")

try:
    settings = Settings()
except Exception as exc:
    import sys
    # Extract the human-readable message from the Pydantic ValidationError
    msg = str(exc)
    # Strip Pydantic noise — print just the value error lines
    lines = [ln.strip() for ln in msg.splitlines() if ln.strip()]
    print("\n" + "="*60, file=sys.stderr)
    print("  ThesisDefender — CONFIGURATION ERROR", file=sys.stderr)
    print("="*60, file=sys.stderr)
    for ln in lines:
        if "Value error" in ln or "required" in ln.lower() or "missing" in ln.lower():
            print(f"  ✗ {ln}", file=sys.stderr)
    print(file=sys.stderr)
    print("  Fix: Copy .env.example → .env and fill in your API keys.", file=sys.stderr)
    print("  Docs: See DEPLOYMENT.md for required environment variables.", file=sys.stderr)
    print("="*60 + "\n", file=sys.stderr)
    sys.exit(1)

