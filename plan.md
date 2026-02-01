# Azure OpenAI Migration & Simplified Streaming Architecture

## Summary

Migrate the deep research pipeline from hardcoded OpenAI/Anthropic models to Azure OpenAI, and simplify the architecture by making SignalR optional with HTTP streaming as the default.

## Environment Variables

Add to `local.settings.json`:

```json
{
  "AZURE_OPENAI_DEPLOYMENT_SUPERVISOR": "gpt-5.2-research-pipeline",
  "AZURE_OPENAI_DEPLOYMENT_WORKER": "gpt-4.1",
  "AZURE_OPENAI_DEPLOYMENT_SUMMARIZATION": "gpt-4.1-mini",
  "AZURE_OPENAI_REASONING_EFFORT": "medium",
  "STREAMING_MODE": "http"
}
```

Note: Existing `OPENAI_ENDPOINT`, `OPENAI_API_KEY` will be reused.

---

## Implementation Steps

### Step 1: Create Centralized Model Configuration

**Create `azure_functions/services/model_config.py`**

Factory module that provides role-based model instances:
- `get_supervisor_model()` - GPT-5.2 with Responses API + reasoning
- `get_worker_model()` - GPT-4.1 for research tasks
- `get_summarization_model()` - GPT-4.1-mini for summarization
- `get_writer_model()` - GPT-4.1 for report writing
- `get_compression_model()` - GPT-4.1 for research compression

All models read deployment names from environment variables with sensible defaults.

### Step 2: Update Source Files to Use Azure Models

| File | Current Model | New Function |
|------|---------------|--------------|
| `src/.../research_agent.py:26` | `openai:gpt-4.1-mini` | `get_worker_model()` |
| `src/.../research_agent.py:28` | `openai:gpt-4.1-mini` | `get_summarization_model()` |
| `src/.../research_agent.py:29` | `openai:gpt-4.1` | `get_compression_model()` |
| `src/.../research_agent_scope.py:32` | `openai:gpt-4.1` | `get_worker_model()` |
| `src/.../research_agent_full.py:27` | `openai:gpt-4.1` | `get_writer_model()` |
| `src/.../multi_agent_supervisor.py:71` | `anthropic:claude-sonnet-4` | `get_supervisor_model()` |
| `src/.../utils.py:42` | `openai:gpt-4.1-mini` | `get_summarization_model()` |

### Step 3: Create Streaming Abstraction

**Create `azure_functions/services/streaming_base.py`**
- `StreamingService` - Abstract base class with `send_to_user()` method
- `NullStreamingService` - No-op implementation for disabled streaming

**Create `azure_functions/services/http_streaming.py`**
- `SSEStreamingService` - In-memory event queues for HTTP Server-Sent Events
- Methods: `subscribe()`, `unsubscribe()`, `send_to_user()`, `stream_events()`

**Create `azure_functions/services/streaming_factory.py`**
- `get_streaming_service()` - Returns appropriate service based on `STREAMING_MODE`
  - `"http"` → SSEStreamingService (default)
  - `"signalr"` → SignalRService
  - `"none"` → NullStreamingService

### Step 4: Update SignalR Service

**Modify `azure_functions/services/signalr_service.py`**
- Inherit from `StreamingService` base class
- No functional changes needed

### Step 5: Update Research Service

**Modify `azure_functions/services/research_service.py`**
- Change constructor: `signalr: SignalRService` → `streaming: StreamingService`
- Rename `self.signalr` → `self.streaming`
- `_send_update()` works unchanged (same interface)

### Step 6: Add HTTP Streaming Endpoint

**Modify `azure_functions/function_app.py`**
- Update service initialization to use `streaming_factory`
- Add new endpoint: `GET /api/research/jobs/{job_id}/stream`
  - Returns SSE stream with research progress events
  - Headers: `Content-Type: text/event-stream`, `Cache-Control: no-cache`
- Make `/negotiate` endpoint conditional (only works if SignalR enabled)

### Step 7: Update local.settings.json

Add new environment variables for model deployments and streaming mode.

---

## Files to Modify

### New Files
- `azure_functions/services/model_config.py`
- `azure_functions/services/streaming_base.py`
- `azure_functions/services/http_streaming.py`
- `azure_functions/services/streaming_factory.py`

### Modified Files
- `azure_functions/services/signalr_service.py` (add base class)
- `azure_functions/services/research_service.py` (use streaming interface)
- `azure_functions/function_app.py` (add SSE endpoint, update init)
- `azure_functions/local.settings.json` (add env vars)
- `src/deep_research_from_scratch/research_agent.py` (model imports)
- `src/deep_research_from_scratch/research_agent_scope.py` (model imports)
- `src/deep_research_from_scratch/research_agent_full.py` (model imports)
- `src/deep_research_from_scratch/multi_agent_supervisor.py` (model imports)
- `src/deep_research_from_scratch/utils.py` (model imports)

---

## Verification

1. **Unit test model config**: Verify models are created with correct Azure settings
2. **Test streaming modes**:
   - `STREAMING_MODE=http` → SSE endpoint works
   - `STREAMING_MODE=none` → No errors, events discarded
3. **Run existing test**: `python azure_functions/test_azure_openai.py`
4. **End-to-end test**:
   ```bash
   # Start function app locally
   cd azure_functions && func start

   # Create job and verify completion
   curl -X POST http://localhost:7071/api/research/jobs \
     -H "Content-Type: application/json" \
     -d '{"query": "What is quantum computing?", "user_id": "test"}'
   ```

---

## Clarification Flow (Stateless)

The existing HTTP API already supports stateless clarifications:
1. Job returns `status: "clarification_needed"` with `clarification_question`
2. Client sends response via `POST /api/research/jobs/{id}/messages`
3. Research continues

No WebSocket/SignalR needed for clarifications.
