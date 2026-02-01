"""Research service integrating LangGraph pipeline with streaming updates."""

import asyncio
import logging
import traceback
from typing import Optional

from langchain_core.messages import AIMessage, HumanMessage

from .research_agent_full import agent

from ..models.job_models import JobStatus, ResearchPhase
from ..models.stream_events import (
    ClarificationEvent,
    CompleteEvent,
    ErrorEvent,
    PhaseEvent,
    ReportChunkEvent,
    ThinkingEvent,
    ToolCallEvent,
    ToolResultEvent,
)
from .cosmos_storage import CosmosStorageService
from .signalr_service import SignalRService

logger = logging.getLogger(__name__)

# Map node names to research phases
PHASE_MAP = {
    "clarify_with_user": (ResearchPhase.SCOPING, "Analyzing your research request..."),
    "write_research_brief": (ResearchPhase.SCOPING, "Generating research brief..."),
    "supervisor_subgraph": (ResearchPhase.RESEARCHING, "Coordinating research agents..."),
    "supervisor": (ResearchPhase.RESEARCHING, "Planning research strategy..."),
    "supervisor_tools": (ResearchPhase.RESEARCHING, "Executing research tasks..."),
    "llm_call": (ResearchPhase.RESEARCHING, "Analyzing information..."),
    "tool_node": (ResearchPhase.RESEARCHING, "Gathering data..."),
    "compress_research": (ResearchPhase.RESEARCHING, "Synthesizing findings..."),
    "final_report_generation": (ResearchPhase.WRITING, "Writing final report..."),
}


class ResearchService:
    """Service for running research pipelines with streaming updates."""

    def __init__(self, storage: CosmosStorageService, signalr: SignalRService):
        """Initialize research service with storage and SignalR services."""
        self.storage = storage
        self.signalr = signalr

    async def _send_update(self, user_id: str, event):
        """Send a streaming update to the user."""
        try:
            await self.signalr.send_to_user(user_id, event)
        except Exception as e:
            logger.warning(f"Failed to send update to user {user_id}: {e}")

    async def run_research_with_streaming(
        self,
        job_id: str,
        user_id: str,
        messages: list[dict],
    ) -> None:
        """Execute the research pipeline with real-time streaming updates."""
        try:
            # Update job status to running
            await self.storage.update_job(
                job_id,
                user_id,
                status=JobStatus.RUNNING,
                phase=ResearchPhase.SCOPING,
            )

            # Convert messages to LangChain format
            lc_messages = []
            for msg in messages:
                if msg["role"] == "user":
                    lc_messages.append(HumanMessage(content=msg["content"]))
                else:
                    lc_messages.append(AIMessage(content=msg["content"]))

            # Track state for detecting clarification vs completion
            final_output = None
            current_phase = ResearchPhase.SCOPING
            thinking_buffer = ""

            # Stream events from the agent
            async for event in agent.astream_events({"messages": lc_messages}, version="v2"):
                event_type = event.get("event")

                # LLM token streaming (thinking updates)
                if event_type == "on_chat_model_stream":
                    chunk = event.get("data", {}).get("chunk")
                    if chunk and hasattr(chunk, "content") and chunk.content:
                        thinking_buffer += chunk.content
                        # Send thinking updates in batches to avoid flooding
                        if len(thinking_buffer) >= 50 or chunk.content.endswith((".", "!", "?", "\n")):
                            await self._send_update(
                                user_id,
                                ThinkingEvent(
                                    content=thinking_buffer,
                                    job_id=job_id,
                                ),
                            )
                            thinking_buffer = ""

                # Node transitions (phase updates)
                elif event_type == "on_chain_start":
                    node_name = event.get("name", "")
                    if node_name in PHASE_MAP:
                        phase, message = PHASE_MAP[node_name]
                        if phase != current_phase:
                            current_phase = phase
                            await self.storage.update_job(job_id, user_id, phase=phase)
                        await self._send_update(
                            user_id,
                            PhaseEvent(
                                phase=phase,
                                message=message,
                                job_id=job_id,
                            ),
                        )

                # Tool calls (search queries, etc.)
                elif event_type == "on_tool_start":
                    tool_name = event.get("name", "unknown")
                    tool_input = event.get("data", {}).get("input", {})
                    # Format input for display
                    if isinstance(tool_input, dict):
                        input_str = tool_input.get("query", str(tool_input))[:200]
                    else:
                        input_str = str(tool_input)[:200]

                    await self._send_update(
                        user_id,
                        ToolCallEvent(
                            tool=tool_name,
                            input=input_str,
                            job_id=job_id,
                        ),
                    )

                # Tool results
                elif event_type == "on_tool_end":
                    tool_name = event.get("name", "unknown")
                    output = event.get("data", {}).get("output", "")
                    # Create brief summary
                    if isinstance(output, str):
                        summary = f"Received {len(output)} characters of data"
                    else:
                        summary = "Tool execution completed"

                    await self._send_update(
                        user_id,
                        ToolResultEvent(
                            tool=tool_name,
                            summary=summary,
                            job_id=job_id,
                        ),
                    )

                # Final graph output
                elif event_type == "on_chain_end":
                    if event.get("name") == "LangGraph":
                        final_output = event.get("data", {}).get("output", {})

            # Flush any remaining thinking buffer
            if thinking_buffer:
                await self._send_update(
                    user_id,
                    ThinkingEvent(content=thinking_buffer, job_id=job_id),
                )

            # Process final output
            await self._process_final_output(job_id, user_id, final_output, messages)

        except asyncio.CancelledError:
            logger.info(f"Research job {job_id} was cancelled")
            await self.storage.update_job(
                job_id,
                user_id,
                status=JobStatus.FAILED,
                error="Job was cancelled",
            )
            await self._send_update(
                user_id,
                ErrorEvent(job_id=job_id, error="Research was cancelled", recoverable=False),
            )
            raise

        except Exception as e:
            logger.error(f"Research job {job_id} failed: {e}\n{traceback.format_exc()}")
            await self.storage.update_job(
                job_id,
                user_id,
                status=JobStatus.FAILED,
                error=str(e),
            )
            await self._send_update(
                user_id,
                ErrorEvent(job_id=job_id, error=str(e), recoverable=False),
            )

    async def _process_final_output(
        self,
        job_id: str,
        user_id: str,
        output: Optional[dict],
        original_messages: list[dict],
    ) -> None:
        """Process the final output from the research pipeline."""
        if not output:
            await self.storage.update_job(
                job_id,
                user_id,
                status=JobStatus.FAILED,
                error="No output received from research pipeline",
            )
            await self._send_update(
                user_id,
                ErrorEvent(job_id=job_id, error="Research produced no output", recoverable=False),
            )
            return

        final_report = output.get("final_report")
        research_brief = output.get("research_brief", "")
        messages = output.get("messages", [])

        if final_report:
            # Research completed successfully
            # Count sources (rough estimate from notes)
            notes = output.get("notes", [])
            sources_count = len(notes)

            await self.storage.update_job(
                job_id,
                user_id,
                status=JobStatus.COMPLETED,
                phase=ResearchPhase.COMPLETED,
                final_report=final_report,
                research_brief=research_brief,
                sources_count=sources_count,
                completed=True,
            )

            await self._send_update(
                user_id,
                CompleteEvent(
                    job_id=job_id,
                    final_report=final_report,
                    research_brief=research_brief,
                    sources_count=sources_count,
                ),
            )

        else:
            # Check if clarification is needed
            # The last AI message should contain the clarification question
            last_ai_message = None
            for msg in reversed(messages):
                if hasattr(msg, "content") and isinstance(msg, AIMessage):
                    last_ai_message = msg.content
                    break
                elif isinstance(msg, str):
                    last_ai_message = msg
                    break

            if last_ai_message:
                # Clarification needed
                clarification_question = last_ai_message

                # Update messages in storage with the clarification
                updated_messages = original_messages.copy()
                updated_messages.append({"role": "assistant", "content": clarification_question})

                await self.storage.update_job(
                    job_id,
                    user_id,
                    status=JobStatus.CLARIFICATION_NEEDED,
                    phase=ResearchPhase.SCOPING,
                    clarification_question=clarification_question,
                    messages=updated_messages,
                )

                await self._send_update(
                    user_id,
                    ClarificationEvent(
                        question=clarification_question,
                        job_id=job_id,
                    ),
                )
            else:
                # Unknown state - mark as failed
                await self.storage.update_job(
                    job_id,
                    user_id,
                    status=JobStatus.FAILED,
                    error="Research ended without report or clarification request",
                )
                await self._send_update(
                    user_id,
                    ErrorEvent(
                        job_id=job_id,
                        error="Research ended unexpectedly",
                        recoverable=False,
                    ),
                )

    async def continue_with_clarification(
        self,
        job_id: str,
        user_id: str,
        user_response: str,
    ) -> None:
        """Continue research after user provides clarification."""
        # Get existing job
        job = await self.storage.get_job(job_id, user_id)
        if not job:
            raise ValueError(f"Job {job_id} not found")

        # Add user's response to messages
        messages = job.messages.copy()
        messages.append({"role": "user", "content": user_response})

        # Update job status
        await self.storage.update_job(
            job_id,
            user_id,
            status=JobStatus.RUNNING,
            messages=messages,
            clarification_question=None,  # Clear the question
        )

        # Continue research with updated messages
        await self.run_research_with_streaming(job_id, user_id, messages)
