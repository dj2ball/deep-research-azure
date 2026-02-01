"""SignalR streaming event models for real-time research updates."""

from enum import Enum
from typing import Optional, Union

from pydantic import BaseModel, Field

from .job_models import ResearchPhase


class StreamEventType(str, Enum):
    """Types of streaming events sent to the client."""

    THINKING = "thinking"
    PHASE = "phase"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    CLARIFICATION = "clarification"
    REPORT_CHUNK = "report_chunk"
    COMPLETE = "complete"
    ERROR = "error"


class ThinkingEvent(BaseModel):
    """LLM reasoning/thinking content streamed to the client."""

    type: StreamEventType = Field(default=StreamEventType.THINKING)
    content: str = Field(..., description="Thinking/reasoning text chunk")
    job_id: str = Field(..., description="Associated job ID")


class PhaseEvent(BaseModel):
    """Research phase transition notification."""

    type: StreamEventType = Field(default=StreamEventType.PHASE)
    phase: ResearchPhase = Field(..., description="New phase entered")
    message: str = Field(..., description="Human-readable phase description")
    job_id: str = Field(..., description="Associated job ID")


class ToolCallEvent(BaseModel):
    """Tool execution notification (e.g., search query)."""

    type: StreamEventType = Field(default=StreamEventType.TOOL_CALL)
    tool: str = Field(..., description="Tool name (e.g., tavily_search)")
    input: str = Field(..., description="Tool input (truncated for UI)")
    job_id: str = Field(..., description="Associated job ID")


class ToolResultEvent(BaseModel):
    """Tool execution result notification."""

    type: StreamEventType = Field(default=StreamEventType.TOOL_RESULT)
    tool: str = Field(..., description="Tool name")
    summary: str = Field(..., description="Brief summary of results")
    job_id: str = Field(..., description="Associated job ID")


class ClarificationEvent(BaseModel):
    """Clarification request from the research agent."""

    type: StreamEventType = Field(default=StreamEventType.CLARIFICATION)
    question: str = Field(..., description="Clarification question for the user")
    job_id: str = Field(..., description="Associated job ID")


class ReportChunkEvent(BaseModel):
    """Chunk of the final report being streamed."""

    type: StreamEventType = Field(default=StreamEventType.REPORT_CHUNK)
    content: str = Field(..., description="Report content chunk (markdown)")
    job_id: str = Field(..., description="Associated job ID")


class CompleteEvent(BaseModel):
    """Research completion notification."""

    type: StreamEventType = Field(default=StreamEventType.COMPLETE)
    job_id: str = Field(..., description="Completed job ID")
    final_report: str = Field(..., description="Complete final report")
    research_brief: Optional[str] = Field(default=None, description="Research brief used")
    sources_count: int = Field(default=0, description="Number of sources consulted")


class ErrorEvent(BaseModel):
    """Error notification."""

    type: StreamEventType = Field(default=StreamEventType.ERROR)
    job_id: str = Field(..., description="Associated job ID")
    error: str = Field(..., description="Error message")
    recoverable: bool = Field(default=False, description="Whether the error is recoverable")


# Union type for all stream events
StreamEvent = Union[
    ThinkingEvent,
    PhaseEvent,
    ToolCallEvent,
    ToolResultEvent,
    ClarificationEvent,
    ReportChunkEvent,
    CompleteEvent,
    ErrorEvent,
]
