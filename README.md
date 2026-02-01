# Azure Functions Research Pipeline

HTTP-callable research pipeline for Azure Static Web Apps with real-time streaming via SignalR.

Uses **Azure OpenAI** (not direct OpenAI/Anthropic) for all LLM calls.

## Setup

### 1. Azure Resources

Create the following Azure resources:
- **Azure OpenAI** - Deploy a GPT-4 model (e.g., gpt-4.1)
- **Azure Cosmos DB for NoSQL** - Database: `research`, Container: `jobs`, Partition key: `/user_id`
- **Azure SignalR Service** (Free tier available) - For real-time streaming
- **Azure Functions** (Consumption or Premium plan)

### 2. Install Dependencies

From the project root:

```bash
pip install azure-cosmos azure-functions langchain-openai httpx
```

Or install all requirements:

```bash
cd azure_functions
pip install -r requirements.txt
```

### 3. Environment Variables

Edit `local.settings.json` with your credentials:

```json
{
    "Values": {
        "FUNCTIONS_WORKER_RUNTIME": "python",

        "OPENAI_API_KEY": "your-azure-openai-key",
        "OPENAI_ENDPOINT": "https://your-resource.openai.azure.com/openai/...",

        "TAVILY_API_KEY": "tvly-...",

        "COSMOS_ENDPOINT": "https://your-account.documents.azure.com:443/",
        "COSMOS_KEY": "your-cosmos-key",
        "COSMOS_DATABASE": "research",
        "COSMOS_CONTAINER": "jobs",

        "AzureSignalRConnectionString": "Endpoint=https://your-signalr.service.signalr.net;AccessKey=...;Version=1.0;"
    }
}
```

### 4. Test Azure OpenAI Connection

Before running the full pipeline, verify Azure OpenAI works:

```bash
cd azure_functions
python test_azure_openai.py
```

This tests:
- Synchronous calls
- Asynchronous calls
- Structured output (Pydantic)
- Tool binding (function calling)

### 5. Run Locally

```bash
func start
```

## API Endpoints

### POST /api/negotiate
Get SignalR connection details.

**Request:**
```json
{"user_id": "user123"}
```

**Response:**
```json
{
    "url": "https://your-signalr.service.signalr.net/client/?hub=research",
    "accessToken": "..."
}
```

### POST /api/research/jobs
Create a new research job.

**Request:**
```json
{
    "query": "What are the latest developments in AI?",
    "user_id": "user123"
}
```

**Response (202 Accepted):**
```json
{
    "job_id": "uuid",
    "status": "pending",
    "message": "Research job created. Connect to SignalR to receive updates."
}
```

### GET /api/research/jobs/{job_id}?user_id=user123
Get job status and results.

### POST /api/research/jobs/{job_id}/messages?user_id=user123
Add clarification response.

**Request:**
```json
{"message": "Focus on generative AI"}
```

### GET /api/health
Health check.

## SignalR Events

Connect to SignalR and listen for `researchUpdate` messages:

```typescript
connection.on("researchUpdate", (event) => {
    switch (event.type) {
        case "thinking":
            // LLM reasoning in progress
            console.log(event.content);
            break;
        case "phase":
            // Phase transition (scoping → researching → writing)
            console.log(event.phase, event.message);
            break;
        case "tool_call":
            // Tool being executed (e.g., tavily_search)
            console.log(`Calling ${event.tool}: ${event.input}`);
            break;
        case "tool_result":
            // Tool completed
            console.log(`${event.tool}: ${event.summary}`);
            break;
        case "clarification":
            // Need user input
            promptUser(event.question);
            break;
        case "complete":
            // Research finished
            displayReport(event.final_report);
            break;
        case "error":
            // Error occurred
            showError(event.error);
            break;
    }
});
```

## React Integration Example

```typescript
import { HubConnectionBuilder } from "@microsoft/signalr";

// Connect to SignalR
const connection = new HubConnectionBuilder()
    .withUrl(`/api/negotiate?user_id=${userId}`)
    .withAutomaticReconnect()
    .build();

await connection.start();

// Listen for updates
connection.on("researchUpdate", handleUpdate);

// Start research
const response = await fetch("/api/research/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, user_id: userId })
});
const { job_id } = await response.json();
```

## Architecture

```
React Frontend (SWA) ←→ Azure SignalR ←→ Azure Functions → LangGraph Pipeline
                                                ↓
                                           Cosmos DB (Jobs)
                                                ↓
                                         Azure OpenAI + Tavily
```

## Deployment

### Deploy to Azure Functions

```bash
func azure functionapp publish <your-function-app-name>
```

### Configure Azure SWA

Add the function app as a linked backend in your Static Web App configuration.

## Troubleshooting

### "No module named 'azure'"
Install Azure SDK packages:
```bash
pip install azure-cosmos azure-functions
```

### Azure OpenAI authentication errors
- Verify `OPENAI_ENDPOINT` includes the full path (e.g., `/openai/deployments/...`)
- Check `OPENAI_API_KEY` is the Azure OpenAI key (not direct OpenAI)
- Ensure API version matches your deployment

### Cosmos DB errors
- Verify container exists with partition key `/user_id`
- Check `COSMOS_ENDPOINT` ends with `:443/`
