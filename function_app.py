"""Azure Functions HTTP API for the research pipeline.

This module provides HTTP endpoints for:
- Creating research jobs
- Getting job status and results
- Adding clarification messages
- SignalR connection negotiation
- Health checks
"""

import asyncio
import json
import logging
import uuid
from datetime import datetime

import azure.functions as func

from .models.job_models import (
    AddMessageRequest,
    CreateJobRequest,
    JobResponse,
    JobResult,
    JobStatus,
)
from .services.cosmos_storage import CosmosStorageService
from .services.research_service import ResearchService
from .services.signalr_service import SignalRService

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize Azure Functions app
app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

# Lazy initialization of services (initialized on first request)
_storage: CosmosStorageService | None = None
_signalr: SignalRService | None = None
_research: ResearchService | None = None


def get_storage() -> CosmosStorageService:
    """Get or create Cosmos DB storage service."""
    global _storage
    if _storage is None:
        _storage = CosmosStorageService()
    return _storage


def get_signalr() -> SignalRService:
    """Get or create SignalR service."""
    global _signalr
    if _signalr is None:
        _signalr = SignalRService()
    return _signalr


def get_research() -> ResearchService:
    """Get or create research service."""
    global _research
    if _research is None:
        _research = ResearchService(get_storage(), get_signalr())
    return _research


def json_response(data: dict, status_code: int = 200) -> func.HttpResponse:
    """Create a JSON HTTP response."""
    return func.HttpResponse(
        body=json.dumps(data, default=str),
        status_code=status_code,
        mimetype="application/json",
    )


def error_response(message: str, status_code: int = 400) -> func.HttpResponse:
    """Create an error JSON response."""
    return json_response({"error": message}, status_code)


# ============================================================================
# SignalR Negotiate Endpoint
# ============================================================================


@app.route(route="negotiate", methods=["POST"])
async def negotiate(req: func.HttpRequest) -> func.HttpResponse:
    """SignalR connection negotiation endpoint.

    The client calls this to get a SignalR connection URL and access token.
    """
    try:
        # Get user_id from query params or body
        user_id = req.params.get("user_id")
        if not user_id:
            try:
                body = req.get_json()
                user_id = body.get("user_id", "anonymous")
            except ValueError:
                user_id = "anonymous"

        signalr = get_signalr()
        negotiate_response = signalr.get_negotiate_response(user_id)

        return json_response(negotiate_response)

    except Exception as e:
        logger.error(f"Negotiate failed: {e}")
        return error_response(str(e), 500)


# ============================================================================
# Research Job Endpoints
# ============================================================================


@app.route(route="research/jobs", methods=["POST"])
async def create_job(req: func.HttpRequest) -> func.HttpResponse:
    """Create a new research job.

    Request body:
    {
        "query": "Your research question",
        "user_id": "optional-user-id"
    }

    Returns 202 Accepted with job_id. Connect to SignalR to receive updates.
    """
    try:
        body = req.get_json()
        request = CreateJobRequest(**body)

        job_id = str(uuid.uuid4())
        user_id = request.user_id or "anonymous"

        # Create job in Cosmos DB
        storage = get_storage()
        await storage.create_job(job_id, user_id, request.query)

        # Spawn background task for research
        research = get_research()
        messages = [{"role": "user", "content": request.query}]

        # Create task but don't await it - let it run in background
        asyncio.create_task(
            research.run_research_with_streaming(job_id, user_id, messages)
        )

        logger.info(f"Created research job {job_id} for user {user_id}")

        return json_response(
            {
                "job_id": job_id,
                "status": "pending",
                "message": "Research job created. Connect to SignalR to receive updates.",
            },
            status_code=202,
        )

    except ValueError as e:
        return error_response(f"Invalid request: {e}", 400)
    except Exception as e:
        logger.error(f"Create job failed: {e}")
        return error_response(str(e), 500)


@app.route(route="research/jobs/{job_id}", methods=["GET"])
async def get_job(req: func.HttpRequest) -> func.HttpResponse:
    """Get job status and results.

    Query params:
    - user_id: User identifier (default: "anonymous")
    """
    try:
        job_id = req.route_params.get("job_id")
        user_id = req.params.get("user_id", "anonymous")

        if not job_id:
            return error_response("job_id is required", 400)

        storage = get_storage()
        job = await storage.get_job(job_id, user_id)

        if not job:
            return error_response("Job not found", 404)

        # Build response
        response = JobResponse(
            job_id=job.id,
            status=job.status,
            phase=job.phase,
            created_at=datetime.fromisoformat(job.created_at),
            updated_at=datetime.fromisoformat(job.updated_at),
            completed_at=datetime.fromisoformat(job.completed_at) if job.completed_at else None,
        )

        if job.status == JobStatus.CLARIFICATION_NEEDED:
            response.clarification_question = job.clarification_question
        elif job.status == JobStatus.COMPLETED and job.final_report:
            response.result = JobResult(
                final_report=job.final_report,
                research_brief=job.research_brief or "",
                sources_count=job.sources_count,
            )
        elif job.status == JobStatus.FAILED:
            response.error = job.error

        return json_response(response.model_dump())

    except Exception as e:
        logger.error(f"Get job failed: {e}")
        return error_response(str(e), 500)


@app.route(route="research/jobs/{job_id}/messages", methods=["POST"])
async def add_message(req: func.HttpRequest) -> func.HttpResponse:
    """Add a clarification message to a job.

    Request body:
    {
        "message": "User's clarification response"
    }

    Query params:
    - user_id: User identifier (default: "anonymous")
    """
    try:
        job_id = req.route_params.get("job_id")
        user_id = req.params.get("user_id", "anonymous")

        if not job_id:
            return error_response("job_id is required", 400)

        body = req.get_json()
        request = AddMessageRequest(**body)

        storage = get_storage()
        job = await storage.get_job(job_id, user_id)

        if not job:
            return error_response("Job not found", 404)

        if job.status != JobStatus.CLARIFICATION_NEEDED:
            return error_response(
                f"Job is not awaiting clarification (status: {job.status})",
                400,
            )

        # Continue research with the clarification
        research = get_research()
        asyncio.create_task(
            research.continue_with_clarification(job_id, user_id, request.message)
        )

        return json_response(
            {
                "job_id": job_id,
                "status": "running",
                "message": "Clarification received. Resuming research...",
            },
            status_code=202,
        )

    except ValueError as e:
        return error_response(f"Invalid request: {e}", 400)
    except Exception as e:
        logger.error(f"Add message failed: {e}")
        return error_response(str(e), 500)


@app.route(route="research/jobs", methods=["GET"])
async def list_jobs(req: func.HttpRequest) -> func.HttpResponse:
    """List jobs for a user.

    Query params:
    - user_id: User identifier (default: "anonymous")
    - limit: Max number of jobs to return (default: 50)
    """
    try:
        user_id = req.params.get("user_id", "anonymous")
        limit = int(req.params.get("limit", "50"))

        storage = get_storage()
        jobs = await storage.list_jobs(user_id, limit)

        return json_response(
            {
                "jobs": [
                    {
                        "job_id": job.id,
                        "status": job.status.value,
                        "phase": job.phase.value,
                        "query": job.query[:100] + "..." if len(job.query) > 100 else job.query,
                        "created_at": job.created_at,
                    }
                    for job in jobs
                ],
                "count": len(jobs),
            }
        )

    except Exception as e:
        logger.error(f"List jobs failed: {e}")
        return error_response(str(e), 500)


@app.route(route="research/jobs/{job_id}", methods=["DELETE"])
async def delete_job(req: func.HttpRequest) -> func.HttpResponse:
    """Delete a job.

    Query params:
    - user_id: User identifier (default: "anonymous")
    """
    try:
        job_id = req.route_params.get("job_id")
        user_id = req.params.get("user_id", "anonymous")

        if not job_id:
            return error_response("job_id is required", 400)

        storage = get_storage()
        deleted = await storage.delete_job(job_id, user_id)

        if not deleted:
            return error_response("Job not found", 404)

        return json_response({"message": "Job deleted", "job_id": job_id})

    except Exception as e:
        logger.error(f"Delete job failed: {e}")
        return error_response(str(e), 500)


# ============================================================================
# Health Check
# ============================================================================


@app.route(route="health", methods=["GET"])
async def health_check(req: func.HttpRequest) -> func.HttpResponse:
    """Health check endpoint."""
    return json_response(
        {
            "status": "healthy",
            "timestamp": datetime.utcnow().isoformat(),
            "service": "research-pipeline",
        }
    )
