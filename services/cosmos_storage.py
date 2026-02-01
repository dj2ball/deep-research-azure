"""Cosmos DB storage service for job persistence."""

import json
import logging
import os
from datetime import datetime
from typing import Optional

from azure.cosmos import CosmosClient, PartitionKey
from azure.cosmos.exceptions import CosmosResourceNotFoundError

from ..models.job_models import JobDocument, JobStatus, ResearchPhase

logger = logging.getLogger(__name__)


class CosmosStorageService:
    """Service for storing and retrieving research jobs in Cosmos DB."""

    def __init__(self):
        """Initialize Cosmos DB client and container."""
        endpoint = os.environ.get("COSMOS_ENDPOINT")
        key = os.environ.get("COSMOS_KEY")
        database_name = os.environ.get("COSMOS_DATABASE", "research")
        container_name = os.environ.get("COSMOS_CONTAINER", "jobs")

        if not endpoint or not key:
            raise ValueError("COSMOS_ENDPOINT and COSMOS_KEY environment variables are required")

        self.client = CosmosClient(endpoint, credential=key)
        self.database = self.client.get_database_client(database_name)
        self.container = self.database.get_container_client(container_name)

    @classmethod
    def create_database_and_container(cls) -> "CosmosStorageService":
        """Create database and container if they don't exist (for initial setup)."""
        endpoint = os.environ.get("COSMOS_ENDPOINT")
        key = os.environ.get("COSMOS_KEY")
        database_name = os.environ.get("COSMOS_DATABASE", "research")
        container_name = os.environ.get("COSMOS_CONTAINER", "jobs")

        client = CosmosClient(endpoint, credential=key)

        # Create database if not exists
        database = client.create_database_if_not_exists(id=database_name)

        # Create container with TTL enabled and user_id as partition key
        container = database.create_container_if_not_exists(
            id=container_name,
            partition_key=PartitionKey(path="/user_id"),
            default_ttl=86400 * 7,  # 7 days TTL
        )

        logger.info(f"Database '{database_name}' and container '{container_name}' ready")
        return cls()

    async def create_job(self, job_id: str, user_id: str, query: str) -> JobDocument:
        """Create a new research job in Cosmos DB."""
        now = datetime.utcnow().isoformat()

        job_doc = JobDocument(
            id=job_id,
            user_id=user_id,
            status=JobStatus.PENDING,
            phase=ResearchPhase.SCOPING,
            query=query,
            messages=[{"role": "user", "content": query}],
            created_at=now,
            updated_at=now,
        )

        self.container.create_item(body=job_doc.model_dump())
        logger.info(f"Created job {job_id} for user {user_id}")
        return job_doc

    async def get_job(self, job_id: str, user_id: str) -> Optional[JobDocument]:
        """Retrieve a job by ID and user_id (partition key)."""
        try:
            item = self.container.read_item(item=job_id, partition_key=user_id)
            return JobDocument(**item)
        except CosmosResourceNotFoundError:
            logger.warning(f"Job {job_id} not found for user {user_id}")
            return None

    async def update_job(
        self,
        job_id: str,
        user_id: str,
        status: Optional[JobStatus] = None,
        phase: Optional[ResearchPhase] = None,
        clarification_question: Optional[str] = None,
        final_report: Optional[str] = None,
        research_brief: Optional[str] = None,
        sources_count: Optional[int] = None,
        error: Optional[str] = None,
        messages: Optional[list[dict]] = None,
        completed: bool = False,
    ) -> Optional[JobDocument]:
        """Update a job with new status, phase, or results."""
        job = await self.get_job(job_id, user_id)
        if not job:
            return None

        # Build update dictionary
        updates = {"updated_at": datetime.utcnow().isoformat()}

        if status is not None:
            updates["status"] = status.value
        if phase is not None:
            updates["phase"] = phase.value
        if clarification_question is not None:
            updates["clarification_question"] = clarification_question
        if final_report is not None:
            updates["final_report"] = final_report
        if research_brief is not None:
            updates["research_brief"] = research_brief
        if sources_count is not None:
            updates["sources_count"] = sources_count
        if error is not None:
            updates["error"] = error
        if messages is not None:
            updates["messages"] = messages
        if completed:
            updates["completed_at"] = datetime.utcnow().isoformat()

        # Merge updates with existing document
        job_dict = job.model_dump()
        job_dict.update(updates)

        self.container.upsert_item(body=job_dict)
        logger.info(f"Updated job {job_id}: {list(updates.keys())}")

        return JobDocument(**job_dict)

    async def add_message(self, job_id: str, user_id: str, role: str, content: str) -> Optional[JobDocument]:
        """Add a message to the job's conversation history."""
        job = await self.get_job(job_id, user_id)
        if not job:
            return None

        messages = job.messages.copy()
        messages.append({"role": role, "content": content})

        return await self.update_job(job_id, user_id, messages=messages)

    async def list_jobs(self, user_id: str, limit: int = 50) -> list[JobDocument]:
        """List jobs for a user, ordered by creation time (descending)."""
        query = """
            SELECT * FROM c
            WHERE c.user_id = @user_id
            ORDER BY c.created_at DESC
            OFFSET 0 LIMIT @limit
        """
        parameters = [
            {"name": "@user_id", "value": user_id},
            {"name": "@limit", "value": limit},
        ]

        items = list(
            self.container.query_items(
                query=query,
                parameters=parameters,
                partition_key=user_id,
            )
        )

        return [JobDocument(**item) for item in items]

    async def delete_job(self, job_id: str, user_id: str) -> bool:
        """Delete a job (soft delete by setting short TTL or hard delete)."""
        try:
            self.container.delete_item(item=job_id, partition_key=user_id)
            logger.info(f"Deleted job {job_id} for user {user_id}")
            return True
        except CosmosResourceNotFoundError:
            return False
