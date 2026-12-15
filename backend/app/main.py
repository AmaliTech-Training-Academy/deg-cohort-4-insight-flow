"""FastAPI application entry point."""

from fastapi import FastAPI

from app.core.config import get_settings

settings = get_settings()
is_prod = settings.environment == "prod"

# Interactive docs and the OpenAPI schema are disabled in production.
app = FastAPI(
    title="InsightFlow API",
    docs_url=None if is_prod else "/docs",
    redoc_url=None if is_prod else "/redoc",
    openapi_url=None if is_prod else "/openapi.json",
)


@app.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    """Public liveness check."""
    return {"status": "ok"}
