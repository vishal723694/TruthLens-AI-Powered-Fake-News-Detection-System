from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from src.api.rate_limit import (
    RateLimitExceeded,
    rate_limit_exception_handler,
    rate_limit_headers_middleware,
)
from src.auth.routes import router as auth_router
from .routes import router

app = FastAPI(
    title="TruthLens API",
    version="1.0.1",
    description="TruthLens authentication and prediction API",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.include_router(router)
app.include_router(auth_router)

# Per-user rate limiting on the token-protected endpoints answers with a
# 429 carrying a Retry-After header once a user is over the limit, and
# advertises the caller's standing on every metered response.
app.add_exception_handler(RateLimitExceeded, rate_limit_exception_handler)
app.middleware("http")(rate_limit_headers_middleware)


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    openapi_schema["components"]["securitySchemes"] = {
        "BearerAuth": {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
        }
    }
    for path in openapi_schema.get("paths", {}).values():
        for operation in path.values():
            if isinstance(operation, dict):
                operation.setdefault("security", [{"BearerAuth": []}])
    app.openapi_schema = openapi_schema
    return app.openapi_schema


app.openapi = custom_openapi
