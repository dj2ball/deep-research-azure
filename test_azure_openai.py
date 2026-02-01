"""Simple test script to verify Azure OpenAI connection."""

import asyncio
import os
from dotenv import load_dotenv

# Load environment variables from local.settings.json values
# For testing, we'll set them directly or load from .env


def load_settings():
    """Load settings from local.settings.json."""
    import json
    settings_path = os.path.join(os.path.dirname(__file__), "local.settings.json")
    with open(settings_path) as f:
        settings = json.load(f)

    for key, value in settings.get("Values", {}).items():
        os.environ[key] = value
    print("Loaded settings from local.settings.json")


def get_model():
    """Get Azure OpenAI model with Responses API for reasoning models."""
    from langchain_openai import AzureChatOpenAI
    return AzureChatOpenAI(
        azure_endpoint=os.environ["OPENAI_ENDPOINT"],
        azure_deployment=os.environ.get("OPENAI_DEPLOYMENT", "gpt-5.2-research-pipeline"),
        api_key=os.environ["OPENAI_API_KEY"],
        api_version="2025-04-01-preview",
        use_responses_api=True,
        reasoning={
            "effort": "medium",
            "summary": "auto",
        },
    )


def test_sync():
    """Test synchronous call to Azure OpenAI."""
    model = get_model()

    print("\n=== Testing Synchronous Call ===")
    response = model.invoke("Say 'Hello from Azure OpenAI!' in exactly those words.")
    print(f"Response: {response.content}")
    return response


async def test_async():
    """Test asynchronous call to Azure OpenAI."""
    model = get_model()

    print("\n=== Testing Asynchronous Call ===")
    response = await model.ainvoke("What is 2 + 2? Answer with just the number.")
    print(f"Response: {response.content}")
    return response


def test_structured_output():
    """Test structured output with Azure OpenAI."""
    from pydantic import BaseModel, Field
    model = get_model()

    class MathAnswer(BaseModel):
        answer: int = Field(description="The numerical answer")
        explanation: str = Field(description="Brief explanation")

    print("\n=== Testing Structured Output ===")
    structured_model = model.with_structured_output(MathAnswer)
    response = structured_model.invoke("What is 15 * 7?")
    print(f"Answer: {response.answer}")
    print(f"Explanation: {response.explanation}")
    return response


def test_tool_binding():
    """Test tool binding with Azure OpenAI."""
    from langchain_core.tools import tool
    model = get_model()

    @tool
    def multiply(a: int, b: int) -> int:
        """Multiply two numbers."""
        return a * b

    print("\n=== Testing Tool Binding ===")
    model_with_tools = model.bind_tools([multiply])
    response = model_with_tools.invoke("What is 6 times 9?")

    if response.tool_calls:
        print(f"Tool called: {response.tool_calls[0]['name']}")
        print(f"Arguments: {response.tool_calls[0]['args']}")
    else:
        print(f"No tool call, response: {response.content}")
    return response


async def test_reasoning_streaming():
    """Test streaming with reasoning output from Responses API."""
    model = get_model()

    print("\n=== Testing Reasoning Streaming ===")
    print("Streaming response with reasoning summary...\n")

    print("[REASONING] ", end="", flush=True)
    in_reasoning = True

    async for chunk in model.astream("What is the square root of 144? Think step by step."):
        if not chunk.content:
            continue

        for block in chunk.content:
            block_type = block.get('type') if isinstance(block, dict) else getattr(block, 'type', None)

            if block_type == 'reasoning':
                # Extract reasoning summary text
                summary = block.get('summary', []) if isinstance(block, dict) else getattr(block, 'summary', [])
                for s in summary:
                    text = s.get('text', '') if isinstance(s, dict) else getattr(s, 'text', '')
                    if text:
                        print(text, end="", flush=True)

            elif block_type == 'text':
                # Switch to output mode
                if in_reasoning:
                    print("\n\n[OUTPUT] ", end="", flush=True)
                    in_reasoning = False
                text = block.get('text', '') if isinstance(block, dict) else getattr(block, 'text', '')
                if text:
                    print(text, end="", flush=True)

    print("\n")


async def test_reasoning_invoke():
    """Test non-streaming invoke to see full reasoning structure."""
    model = get_model()

    print("\n=== Testing Reasoning Invoke (non-streaming) ===")
    response = await model.ainvoke("What is 17 + 28? Think through it.")

    for block in response.content:
        block_type = block.get('type') if isinstance(block, dict) else getattr(block, 'type', None)

        if block_type == 'reasoning':
            summary = block.get('summary', []) if isinstance(block, dict) else getattr(block, 'summary', [])
            print("[REASONING]")
            for s in summary:
                text = s.get('text', '') if isinstance(s, dict) else getattr(s, 'text', '')
                print(f"  {text}")

        elif block_type == 'text':
            text = block.get('text', '') if isinstance(block, dict) else getattr(block, 'text', '')
            print(f"[OUTPUT] {text}")

    print()


if __name__ == "__main__":
    # Load settings
    load_settings()

    print("Testing Azure OpenAI connection...")
    print(f"Endpoint: {os.environ.get('OPENAI_ENDPOINT', 'NOT SET')[:50]}...")

    try:
        # Test sync
        test_sync()

        # Test async
        asyncio.run(test_async())

        # Test reasoning (Responses API feature)
        asyncio.run(test_reasoning_invoke())
        asyncio.run(test_reasoning_streaming())

        # Test structured output
        test_structured_output()

        # Test tool binding
        test_tool_binding()

        print("\n✓ All tests passed!")

    except Exception as e:
        print(f"\n✗ Test failed: {e}")
        import traceback
        traceback.print_exc()
