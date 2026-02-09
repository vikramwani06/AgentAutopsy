"""API routes — orchestration only, no business logic.

Routes handle:
- Request validation
- Dependency injection
- Error handling
- Response formatting
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from agent_autopsy.api.schemas import (
    AutopsyRequest,
    AutopsyResponseSchema,
    ErrorResponse,
    HealthResponse,
)
from agent_autopsy.config import Settings, get_settings
from agent_autopsy.core.engine import run_autopsy
from agent_autopsy.explainers.base import Explainer
from agent_autopsy.explainers.llm_explainer import create_explainer
from agent_autopsy.providers.base import ProviderError
from agent_autopsy.providers.registry import available_providers

logger = logging.getLogger(__name__)

router = APIRouter()


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------


def get_explainer(settings: Settings = Depends(get_settings)) -> Optional[Explainer]:
    """Dependency: resolve the optional LLM explainer."""
    return create_explainer(settings)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post(
    "/autopsy",
    response_model=AutopsyResponseSchema,
    responses={
        400: {"model": ErrorResponse, "description": "Invalid request"},
        404: {"model": ErrorResponse, "description": "Trace not found"},
        502: {"model": ErrorResponse, "description": "Provider error"},
    },
    summary="Run an autopsy on an agent trace",
    description=(
        "Accepts a trace ID and provider name, fetches the trace, "
        "runs all failure detectors, and returns a complete autopsy."
    ),
)
async def run_autopsy_endpoint(
    request: AutopsyRequest,
    settings: Settings = Depends(get_settings),
    explainer: Optional[Explainer] = Depends(get_explainer),
) -> AutopsyResponseSchema:
    """Execute a full autopsy on the given trace."""
    logger.info(
        "Autopsy request: provider=%s, trace_id=%s",
        request.provider,
        request.trace_id,
    )

    try:
        response = await run_autopsy(
            provider_name=request.provider,
            trace_id=request.trace_id,
            settings=settings,
            explainer=explainer,
        )
        return AutopsyResponseSchema(
            result=response.result,
            report=response.report,
            llm_explanation=response.llm_explanation,
            enhanced_data=response.enhanced_data,
        )
    except ProviderError as exc:
        logger.warning("Provider error: %s", exc)
        status_code = 404 if "not found" in str(exc).lower() else 502
        raise HTTPException(
            status_code=status_code,
            detail=ErrorResponse(
                error="provider_error",
                message=str(exc),
                trace_id=request.trace_id,
            ).model_dump(),
        )
    except ValueError as exc:
        logger.warning("Validation error: %s", exc)
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                error="validation_error",
                message=str(exc),
                trace_id=request.trace_id,
            ).model_dump(),
        )


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Health check",
)
async def health_check(
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Return application health status."""
    return HealthResponse(
        status="ok",
        version=settings.app_version,
        llm_enabled=settings.is_llm_available,
        available_providers=available_providers(),
    )
