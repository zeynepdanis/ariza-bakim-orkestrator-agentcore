"""Property-based test for LLMClient.embed embedding order and fidelity.

# Feature: aws-bedrock-integration, Property 4: Embedding order and fidelity

Validates: Requirements 3.1, 3.2, 3.3

Uses Hypothesis with a mocked boto3 bedrock-runtime client (no real AWS calls).
`boto3.client` is patched and the runtime client's `invoke_model` returns a known
embedding vector per call, derived from the input text of that call. The test
asserts that the result length equals the input length and that each returned
vector equals the embedding produced for the input text at the same position
(correct ordering and fidelity).
"""
from __future__ import annotations

import io
import json
from unittest.mock import MagicMock, patch

from hypothesis import given, settings
from hypothesis import strategies as st

import llm_client


def _embedding_for(text: str) -> list[float]:
    """Deterministic, content-derived embedding vector for an input text.

    Distinct content yields distinct vectors, so an out-of-order or dropped
    result would be detectable.
    """
    codepoints = [ord(c) for c in text]
    return [
        float(len(text)),
        float(sum(codepoints)),
        float(codepoints[0]) if codepoints else -1.0,
        float(codepoints[-1]) if codepoints else -2.0,
    ]


class _Body:
    """Stand-in for the streaming body returned by boto3 invoke_model."""

    def __init__(self, payload: bytes) -> None:
        self._stream = io.BytesIO(payload)

    def read(self) -> bytes:
        return self._stream.read()


def _make_runtime_client() -> MagicMock:
    """Build a mocked bedrock-runtime client whose invoke_model echoes a
    content-derived embedding for the text in the request body."""

    def _invoke_model(*, modelId, body):  # noqa: N803 (match boto3 kwarg name)
        request = json.loads(body)
        text = request["inputText"]
        payload = json.dumps({"embedding": _embedding_for(text)}).encode("utf-8")
        return {"body": _Body(payload)}

    runtime = MagicMock()
    runtime.invoke_model.side_effect = _invoke_model
    return runtime


@settings(max_examples=200)
@given(texts=st.lists(st.text(max_size=40), max_size=12))
def test_embed_preserves_order_and_fidelity(texts):
    # Mock boto3.client so no real AWS client is ever constructed.
    with patch.object(llm_client.boto3, "client",
                      return_value=_make_runtime_client()):
        client = llm_client.LLMClient(mock=False)
        result = client.embed(texts)

    # Length matches input length (Requirement 3.1).
    assert len(result) == len(texts)

    # Each element equals the vector Bedrock returned for the input at the same
    # position — correct ordering (3.2) and fidelity (3.3).
    for returned, text in zip(result, texts):
        assert returned == _embedding_for(text)
