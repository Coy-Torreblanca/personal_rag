"""FastAPI application entry point for the 30ai API service.

This module initializes the FastAPI application with:
- CORS middleware configured for the frontend origin
- Routers for authentication and document management
- The MCP server for Claude's connector (mcp_server.py)
- Health check and root endpoints for service discovery

Environment variables expected:
- DATABASE_URL: PostgreSQL connection string (default: localhost)
- REDIS_URL: Redis connection string for Celery broker (default: localhost)
- BUCKET_NAME: S3/R2 bucket name for document storage
- API_AUTH, ACCESS_TEAM_DOMAIN, ACCESS_AUD: the login check (see access.py)
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .access import RequireAccess, access_settings
from .auth_routes import router as auth_router
from .document_routes import router as document_router
from .mcp_server import mcp

from logutil import get_logger, setup_logging
from logutil.middleware import add_logging_middleware

# Configure structured logging
setup_logging()
logger = get_logger(__name__)

logger.info("Starting 30ai API server")

# The MCP route (below) needs its session manager running for the app's lifetime.
mcp_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    async with mcp.session_manager.run():
        yield


app = FastAPI(
    lifespan=lifespan,
    title="30ai API",
    description="AI-powered business intelligence platform — document ingestion, processing, and retrieval API",
    version="0.1.0",
)

# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------
# Added first, so CORS and request logging wrap it and see refusals too.
access = access_settings(os.environ)
if access:
    app.add_middleware(RequireAccess, **access)
else:
    logger.warning("API_AUTH=none: requests are not authenticated")

# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------
# Restrict origins in production; wildcards allowed here for local development.
# Read allowed origins from CORS_ALLOWED_ORIGINS (comma-separated).
# Defaults to the local frontend dev server origin.
allowed_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:3000").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,  # Frontend origin(s)
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add request logging middleware
add_logging_middleware(app)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(auth_router)
app.include_router(document_router)
# Claude's connector: /api/mcp, behind the same login as everything else.
app.router.routes.extend(mcp_app.routes)


@app.get("/")
def read_root() -> dict[str, str]:
    """Root endpoint.

    Returns a welcome message for the API.

    Returns:
        dict: A simple greeting message.
    """
    logger.info("Root endpoint called")
    return {"message": "Welcome to 30ai API"}


@app.get("/health")
def health_check() -> dict[str, str]:
    """Health check endpoint.

    Used by load balancers and orchestrators to verify the service is alive.

    Returns:
        dict: Status indicating the service is healthy.
    """
    logger.debug("Health check endpoint called")
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn

    logger.info("Running uvicorn server on 0.0.0.0:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000)
