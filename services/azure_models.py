"""Azure OpenAI model configuration.

Provides model instances configured for Azure OpenAI instead of direct OpenAI/Anthropic.
Uses the Responses API for reasoning models (o1, o3, etc.).
"""

import os
from langchain_openai import AzureChatOpenAI


def get_model(
    max_tokens: int | None = None,
    reasoning_effort: str = "medium",
) -> AzureChatOpenAI:
    """Create an Azure OpenAI chat model instance using Responses API.

    Args:
        max_tokens: Maximum tokens for response. None allows model to decide.
        reasoning_effort: Effort level for reasoning models ('low', 'medium', 'high').
    """
    return AzureChatOpenAI(
        azure_endpoint=os.environ["OPENAI_ENDPOINT"],
        azure_deployment=os.environ.get("OPENAI_DEPLOYMENT", "gpt-5.2-research-pipeline"),
        api_key=os.environ["OPENAI_API_KEY"],
        api_version="2025-04-01-preview",
        max_tokens=max_tokens,
        use_responses_api=True,
        reasoning={
            "effort": reasoning_effort,
            "summary": "auto",
        },
    )


def get_model_legacy(max_tokens: int = 4096) -> AzureChatOpenAI:
    """Create a legacy Azure OpenAI chat model (Chat Completions API).

    Use this for non-reasoning models like GPT-4o.
    """
    return AzureChatOpenAI(
        azure_endpoint=os.environ["OPENAI_ENDPOINT"],
        azure_deployment=os.environ.get("OPENAI_DEPLOYMENT_LEGACY", "gpt-4o"),
        api_key=os.environ["OPENAI_API_KEY"],
        api_version="2025-04-01-preview",
        max_tokens=max_tokens,
        temperature=0.0,
    )


# Pre-configured model instances for reasoning (Responses API)
model = get_model(reasoning_effort="medium")
model_high_effort = get_model(reasoning_effort="high")

# Legacy model for non-reasoning tasks
model_legacy = get_model_legacy(max_tokens=4096)
