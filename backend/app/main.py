"""FastAPI application entry point."""

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import auth, ingestion, metrics, users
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

# Answer only requests addressed to our own host names (blocks Host-header tricks).
# Added last, so it is the outermost layer and runs before anything else.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Any error we did not plan for: a generic JSON 500, never the error's details.

    Starlette re-raises the exception after this response, so the server log
    still gets the full traceback. HTTPException and 422 keep their own handlers.
    """
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Metrics answer a bad parameter with 400 and one plain message (their API contract).

    Every other endpoint keeps FastAPI's standard 422 with the list of errors.
    """
    if not request.url.path.startswith("/api/metrics/"):
        return await request_validation_exception_handler(request, exc)
    first = exc.errors()[0]
    field = first["loc"][-1] if first.get("loc") else "request"
    return JSONResponse(status_code=400, content={"detail": f"{field}: {first['msg']}"})


@app.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    """Public liveness check."""
    return {"status": "ok"}


app.include_router(auth.public_router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(ingestion.router, prefix="/api")
app.include_router(metrics.router, prefix="/api")
