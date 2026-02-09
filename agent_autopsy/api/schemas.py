"""API request/response schemas — strict validation, no business logic."""

from typing import Optional

from pydantic import BaseModel, Field

from agent_autopsy.core.models import (
    AutopsyReport,
    AutopsyResult,
    AutopsyStatus,
    DetectedFailure,
    Severity,
)


class AutopsyRequest(BaseModel):
    """Request body for the autopsy endpoint.

    Only two fields are allowed: provider and trace_id.
    No prompts, agent code, state schemas, or configuration.
    """

    provider: str = Field(
        description="Observability provider name (e.g. 'langfuse')",
        examples=["langfuse"],
    )
    trace_id: str = Field(
        description="Trace ID from the observability provider",
        min_length=1,
    )


class AutopsyResponseSchema(BaseModel):
    """Response body for the autopsy endpoint."""

    result: AutopsyResult = Field(description="Machine-readable autopsy result")
    report: AutopsyReport = Field(description="Human-readable autopsy report")
    llm_explanation: Optional[str] = Field(
        default=None,
        description="Optional LLM-generated narrative (never influences detection)",
    )
    enhanced_data: Optional[dict] = Field(
        default=None,
        description="Enhanced data for detailed visualization (tool calls, planner decisions, etc.)",
    )


class HealthResponse(BaseModel):
    """Health check response."""

    status: str = Field(default="ok")
    version: str
    llm_enabled: bool
    available_providers: list[str]


class ErrorResponse(BaseModel):
    """Standardized error response."""

    error: str = Field(description="Error type")
    message: str = Field(description="Human-readable error message")
    trace_id: Optional[str] = Field(default=None, description="Related trace ID")
