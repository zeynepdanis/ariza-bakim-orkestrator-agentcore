"""Property-based test for AWS Bedrock chat request shaping.

# Feature: aws-bedrock-integration, Property 2: Chat request shaping

Validates: Requirements 1.1, 1.2

For any system prompt, user prompt, and temperature value, when `chat` is
invoked with Mock_Mode disabled, the Converse request SHALL use the configured
Chat_Model id, include the system prompt and the user prompt as the user
message content, and set `inferenceConfig.temperature` to the supplied
temperature. The boto3 client is mocked so no real AWS calls are made.
"""
from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock, patch

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

# Make the project root importable when running pytest from anywhere.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import config  # noqa: E402
from llm_client import LLMClient  # noqa: E402


def _collect_text(content) -> str:
    """Concatenate all text blocks from a Converse message `content` list."""
    return " ".join(
        block["text"] for block in content if isinstance(block, dict) and "text" in block
    )


# Feature: aws-bedrock-integration, Property 2: Chat request shaping
@settings(max_examples=200, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    system=st.text(),
    user=st.text(),
    temperature=st.floats(
        min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False
    ),
)
def test_chat_request_shaping(system: str, user: str, temperature: float) -> None:
    # A fake bedrock-runtime client whose `converse` returns a well-formed
    # response and records the kwargs it was called with.
    fake_runtime = MagicMock()
    fake_runtime.converse.return_value = {
        "output": {"message": {"role": "assistant", "content": [{"text": "ok"}]}}
    }

    with patch("llm_client.boto3.client", return_value=fake_runtime) as mock_client:
        client = LLMClient(mock=False)
        client.chat(system, user, temperature=temperature)

    # The bedrock-runtime client was constructed (no real AWS call happened).
    mock_client.assert_called_with("bedrock-runtime", region_name=client.region)

    # Exactly one converse request was issued; capture its kwargs.
    assert fake_runtime.converse.call_count == 1
    request = fake_runtime.converse.call_args.kwargs

    # modelId equals the configured Chat_Model.
    assert request["modelId"] == config.BEDROCK_CHAT_MODEL_ID
    assert request["modelId"] == client.chat_model

    # System prompt is present in the request.
    system_text = _collect_text(request["system"])
    assert system in system_text

    # User prompt is present as the user message content.
    user_messages = [m for m in request["messages"] if m.get("role") == "user"]
    assert user_messages, "expected a user message in the converse request"
    user_text = _collect_text(user_messages[0]["content"])
    assert user in user_text

    # inferenceConfig.temperature equals the supplied temperature.
    assert request["inferenceConfig"]["temperature"] == float(temperature)
