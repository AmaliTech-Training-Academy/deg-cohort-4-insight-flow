"""FastAPI application entry point."""

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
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

# Sent with every API answer: the browser must not guess content types, show the API
# in a frame, send our URLs to other sites, or keep answers (tokens, data) in its cache.
API_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}
# Production runs behind HTTPS: browsers must then never use plain HTTP for us.
HSTS = "max-age=31536000; includeSubDomains"


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Add the security headers to API answers (not to the dev-only /docs pages)."""
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        for name, value in API_SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
    if is_prod:
        response.headers.setdefault("Strict-Transport-Security", HSTS)
    return response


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

    Every other endpoint gives FastAPI's usual 422 list of errors, but without the
    values that were sent ("input"), so a rejected password is never sent back.
    """
    if not request.url.path.startswith("/api/metrics/"):
        errors = [
            {key: value for key, value in error.items() if key not in ("input", "url")}
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": jsonable_encoder(errors)},
        )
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
