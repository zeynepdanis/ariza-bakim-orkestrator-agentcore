"""Unit/example tests for LLMClient.chat (Task 3.3).

These cover non-universal behaviors of `chat`:
- The configured default temperature (config.LLM_TEMPERATURE) is applied to the
  Converse `inferenceConfig` when the `temperature` argument is omitted
  (Requirement 1.3).
- The public signature of `chat` is preserved:
  chat(self, system, user, *, mock=None, temperature=None) -> str
  (Requirement 1.5).

All AWS interaction is mocked with unittest.mock; no real AWS calls are made.
"""
from __future__ import annotations

import inspect
import os
import sys
from unittest.mock import MagicMock, patch

# Make the project root importable when running pytest from anywhere.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import config  # noqa: E402
from llm_client import LLMClient  # noqa: E402


def _make_client_with_mocked_runtime(converse_text: str = "hello"):
    """Return (client, fake_runtime) where the runtime client is fully mocked.

    The client is constructed with mock=False so chat() takes the real Bedrock
    code path, but `_runtime_client()` is replaced with a MagicMock whose
    `converse` returns a well-formed Converse response.
    """
    client = LLMClient(mock=False)
    fake_runtime = MagicMock()
    fake_runtime.converse.return_value = {
        "output": {"message": {"role": "assistant",
                               "content": [{"text": converse_text}]}}
    }
    client._runtime_client = MagicMock(return_value=fake_runtime)
    return client, fake_runtime


def test_default_temperature_applied_when_omitted():
    """When `temperature` is omitted, config.LLM_TEMPERATURE is sent to Bedrock."""
    client, fake_runtime = _make_client_with_mocked_runtime()

    result = client.chat("system prompt", "user prompt")

    assert result == "hello"
    fake_runtime.converse.assert_called_once()
    _, kwargs = fake_runtime.converse.call_args
    assert kwargs["inferenceConfig"]["temperature"] == float(config.LLM_TEMPERATURE)


def test_default_temperature_uses_instance_default_not_hardcoded():
    """The applied default tracks the client's configured temperature."""
    client, fake_runtime = _make_client_with_mocked_runtime()
    # Simulate a deployment-configured default temperature on the instance.
    client.temperature = 0.42

    client.chat("system prompt", "user prompt")

    _, kwargs = fake_runtime.converse.call_args
    assert kwargs["inferenceConfig"]["temperature"] == 0.42


def test_supplied_temperature_overrides_default():
    """An explicit temperature argument overrides the configured default."""
    client, fake_runtime = _make_client_with_mocked_runtime()
    client.temperature = 0.1

    client.chat("system prompt", "user prompt", temperature=0.9)

    _, kwargs = fake_runtime.converse.call_args
    assert kwargs["inferenceConfig"]["temperature"] == 0.9


def test_chat_public_signature_preserved():
    """chat(self, system, user, *, mock=None, temperature=None) -> str."""
    sig = inspect.signature(LLMClient.chat)
    params = list(sig.parameters.values())

    names = [p.name for p in params]
    assert names == ["self", "system", "user", "mock", "temperature"]

    # `system` and `user` are positional-or-keyword with no default.
    assert params[1].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert params[1].default is inspect.Parameter.empty
    assert params[2].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert params[2].default is inspect.Parameter.empty

    # `mock` and `temperature` are keyword-only with default None.
    mock_param = sig.parameters["mock"]
    temp_param = sig.parameters["temperature"]
    assert mock_param.kind is inspect.Parameter.KEYWORD_ONLY
    assert mock_param.default is None
    assert temp_param.kind is inspect.Parameter.KEYWORD_ONLY
    assert temp_param.default is None

    # Return annotation is `str`.
    assert sig.return_annotation in (str, "str")


def test_chat_no_aws_call_in_mock_mode_default_string():
    """Sanity: mock mode never constructs/uses a runtime client for chat."""
    with patch("boto3.client") as boto_client:
        client = LLMClient(mock=True)
        out = client.chat("sys", "this is the user prompt")
        assert out.startswith("[MOCK]")
        boto_client.assert_not_called()
