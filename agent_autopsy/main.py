"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from agent_autopsy.api.routes import router
from agent_autopsy.config import get_settings


def _configure_logging(level: str) -> None:
    """Configure application logging."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: startup and shutdown."""
    settings = get_settings()
    _configure_logging(settings.log_level)
    logger = logging.getLogger(__name__)
    logger.info("Starting %s v%s", settings.app_name, settings.app_version)
    logger.info("LLM explanation: %s", "enabled" if settings.is_llm_available else "disabled")
    yield
    logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    """Application factory."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Universal Agent Autopsy Framework — post-execution semantic "
            "failure analysis for agent workflows using observability traces."
        ),
        lifespan=lifespan,
    )
    app.include_router(router, prefix="/api/v1", tags=["autopsy"])
    
    # Add health check endpoint
    @app.get("/health", tags=["health"])
    async def health_check():
        """Health check endpoint for Docker and monitoring."""
        return {"status": "healthy", "version": settings.app_version}
    
    return app


app = create_app()
