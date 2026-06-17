"""Unit/example tests for ``LLMClient.vision`` (AWS Bedrock integration).

Feature: aws-bedrock-integration, Task 4.3
Validates: Requirements 2.3, 2.4, 2.6

These are example-based unit tests (not property tests). All AWS interaction is
isolated with a mocked ``boto3`` client, so no real AWS calls or credentials are
needed. They cover the non-universal vision behaviours:

- Undetectable media type falls back to the configured default format
  (``png``) -- i.e. no detected media-type information was supplied (Req 2.3).
- A missing image path raises ``FileNotFoundError`` whose message includes the
  offending path, *before* any AWS client is constructed or called (Req 2.4).
- The public signature of ``vision`` is preserved:
  ``vision(self, prompt, image_path, *, mock=None) -> str`` (Req 2.6).
"""
from __future__ import annotations

import inspect
import os
import sys
from unittest.mock import patch

import pytest

# Make the repository root importable regardless of pytest's import mode.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import llm_client  # noqa: E402
from llm_client import LLMClient, _DEFAULT_MEDIA_FORMAT  # noqa: E402


def _converse_response(text: str) -> dict:
    """Build a minimal well-formed Converse response carrying ``text``."""
    return {"output": {"message": {"role": "assistant",
                                   "content": [{"text": text}]}}}


# --------------------------------------------------------------------------
# Requirement 2.3: undetectable media type -> configured default fallback
# --------------------------------------------------------------------------
def test_vision_undetectable_media_type_falls_back_to_default_format(tmp_path):
    """An image whose media type cannot be detected uses the default format.

    The file has an extension ``mimetypes`` does not recognise and content that
    is not a recognised image, so detection yields no media-type information.
    The Converse image block must then carry the configured default format
    (``png``), and ``vision`` must still return the stripped assistant text.
    """
    image_file = tmp_path / "scan.unknownext"
    image_file.write_bytes(b"this is not a recognisable image payload")

    with patch("llm_client.boto3.client") as mock_boto_client:
        runtime = mock_boto_client.return_value
        runtime.converse.return_value = _converse_response("  ariza tespiti  \n")

        client = LLMClient(mock=False)
        result = client.vision("Bu goruntuyu yorumla", str(image_file))

    # Return value is the stripped assistant text.
    assert result == "ariza tespiti"

    # Exactly one converse call was made.
    runtime.converse.assert_called_once()

    # The image content block fell back to the configured default format,
    # because no media-type information could be detected from the file.
    kwargs = runtime.converse.call_args.kwargs
    image_block = kwargs["messages"][0]["content"][1]["image"]
    assert image_block["format"] == _DEFAULT_MEDIA_FORMAT
    assert _DEFAULT_MEDIA_FORMAT == "png"
    # The raw file bytes are carried through unchanged.
    assert image_block["source"]["bytes"] == image_file.read_bytes()


# --------------------------------------------------------------------------
# Requirement 2.4: missing image path raises before any AWS call
# --------------------------------------------------------------------------
def test_vision_missing_image_path_raises_filenotfound_with_path(tmp_path):
    """A non-existent image path raises ``FileNotFoundError`` naming the path."""
    missing_path = str(tmp_path / "does_not_exist.png")

    with patch("llm_client.boto3.client") as mock_boto_client:
        client = LLMClient(mock=False)
        with pytest.raises(FileNotFoundError) as excinfo:
            client.vision("yorumla", missing_path)

    # The error message identifies the missing path.
    assert missing_path in str(excinfo.value)

    # The failure happened before any AWS client was constructed or called.
    mock_boto_client.assert_not_called()


def test_vision_missing_image_path_does_not_invoke_runtime(tmp_path):
    """No Converse call is attempted when the image path is missing."""
    missing_path = str(tmp_path / "absent.jpg")

    with patch("llm_client.boto3.client") as mock_boto_client:
        runtime = mock_boto_client.return_value
        client = LLMClient(mock=False)
        with pytest.raises(FileNotFoundError):
            client.vision("yorumla", missing_path)

    runtime.converse.assert_not_called()


# --------------------------------------------------------------------------
# Requirement 2.6: public signature preserved
# --------------------------------------------------------------------------
def test_vision_public_signature_preserved():
    """``vision`` keeps the signature ``(self, prompt, image_path, *, mock=None) -> str``."""
    sig = inspect.signature(LLMClient.vision)
    params = list(sig.parameters.values())

    names = [p.name for p in params]
    assert names == ["self", "prompt", "image_path", "mock"]

    prompt_p, image_p, mock_p = params[1], params[2], params[3]

    # prompt and image_path are positional-or-keyword and required.
    assert prompt_p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert prompt_p.default is inspect.Parameter.empty
    assert image_p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert image_p.default is inspect.Parameter.empty

    # mock is keyword-only and defaults to None.
    assert mock_p.kind is inspect.Parameter.KEYWORD_ONLY
    assert mock_p.default is None

    # Return annotation is str.
    assert sig.return_annotation is str


def test_vision_mock_mode_returns_string_without_aws():
    """In mock mode ``vision`` returns a string without touching boto3."""
    with patch("llm_client.boto3.client") as mock_boto_client:
        client = LLMClient(mock=True)
        result = client.vision("yorumla", "any/path/even/if/missing.png",
                                mock="[MOCK] sonuc")

    assert result == "[MOCK] sonuc"
    assert isinstance(result, str)
    mock_boto_client.assert_not_called()
