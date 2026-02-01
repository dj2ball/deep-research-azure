"""Pydantic models for API requests and responses."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    """Status of a research job."""

    PENDING = "pending"
    RUNNING = "running"
    CLARIFICATION_NEEDED = "clarification_needed"
    COMPLETED = "completed"
    FAILED = "failed"


class ResearchPhase(str, Enum):
    """Current phase of research execution."""

    SCOPING = "scoping"
    RESEARCHING = "researching"
    WRITING = "writing"
    COMPLETED = "completed"


class CreateJobRequest(BaseModel):
    """Request model for creating a new research job."""

    query: str = Field(..., min_length=1, max_length=10000, description="The research query")
    user_id: Optional[str] = Field(default="anonymous", description="User identifier for job tracking")


class AddMessageRequest(BaseModel):
    """Request model for adding a clarification message to a job."""

    message: str = Field(..., min_length=1, max_length=10000, description="User's clarification response")


class JobResult(BaseModel):
    """Result of a completed research job."""

    final_report: str = Field(..., description="The final research report in markdown format")
    research_brief: str = Field(default="", description="The generated research brief")
    sources_count: int = Field(default=0, description="Number of sources consulted")


class JobResponse(BaseModel):
    """Response model for job status queries."""

    job_id: str = Field(..., description="Unique job identifier")
    status: JobStatus = Field(..., description="Current job status")
    phase: Optional[ResearchPhase] = Field(default=None, description="Current research phase")
    progress_message: Optional[str] = Field(default=None, description="Human-readable progress message")
    clarification_question: Optional[str] = Field(
        default=None, description="Question to ask the user if clarification is needed"
    )
    result: Optional[JobResult] = Field(default=None, description="Research results when completed")
    error: Optional[str] = Field(default=None, description="Error message if job failed")
    created_at: datetime = Field(..., description="Job creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")
    completed_at: Optional[datetime] = Field(default=None, description="Completion timestamp")


class JobDocument(BaseModel):
    """Cosmos DB document model for storing job state."""

    id: str = Field(..., description="Job ID (Cosmos DB document ID)")
    user_id: str = Field(..., description="User ID (partition key)")
    status: JobStatus = Field(default=JobStatus.PENDING)
    phase: ResearchPhase = Field(default=ResearchPhase.SCOPING)
    query: str = Field(..., description="Original research query")
    messages: list[dict] = Field(default_factory=list, description="Conversation history")
    clarification_question: Optional[str] = None
    final_report: Optional[str] = None
    research_brief: Optional[str] = None
    sources_count: int = 0
    error: Optional[str] = None
    created_at: str = Field(..., description="ISO format timestamp")
    updated_at: str = Field(..., description="ISO format timestamp")
    completed_at: Optional[str] = None
    ttl: int = Field(default=86400 * 7, description="Time to live in seconds (7 days)")
