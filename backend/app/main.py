"""FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, ingestion, users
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

# Only the frontend origins listed in CORS_ORIGINS may call the API from a browser.
# Tokens travel in the Authorization header, so no cookies (credentials) are needed.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    """Public liveness check."""
    return {"status": "ok"}


app.include_router(auth.public_router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(ingestion.router, prefix="/api")
