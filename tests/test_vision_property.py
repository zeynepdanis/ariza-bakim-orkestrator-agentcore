# Feature: aws-bedrock-integration, Property 3: Vision request shaping
"""Property-based test for LLMClient.vision request shaping.

Property 3 (design.md): For any text prompt and any readable image file with a
detectable media type, when `vision` is invoked with Mock_Mode disabled, the
Converse request SHALL use the configured Vision_Model id, include the prompt
text, include an image content block carrying the file's bytes, and set the
image block format to the detected media type.

Validates: Requirements 2.1, 2.2

AWS is fully isolated: `boto3.client` is patched so the returned
`bedrock-runtime` client's `converse` method is a mock that captures the request
kwargs and returns a well-formed Converse response. No real AWS calls are made.
"""
from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock, patch

from hypothesis import given, settings
from hypothesis import strategies as st

# Make the project root importable when pytest is run from elsewhere.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
import llm_client
from llm_client import LLMClient

# Extensions whose media type `mimetypes.guess_type` reliably detects, mapped to
# the Bedrock image `format` token the client should emit for each.
_EXT_TO_EXPECTED_FORMAT = {
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".gif": "gif",
}


def _build_converse_response(text: str = "yorum") -> dict:
    """A well-formed Converse response so `_extract_converse_text` succeeds."""
    return {
        "output": {"message": {"role": "assistant", "content": [{"text": text}]}}
    }


@settings(max_examples=150, deadline=None)
@given(
    prompt=st.text(),
    image_bytes=st.binary(min_size=0, max_size=256),
    ext=st.sampled_from(sorted(_EXT_TO_EXPECTED_FORMAT)),
)
def test_vision_request_shaping(tmp_path_factory, prompt, image_bytes, ext):
    # Arrange: write an image file of a detectable type to a temp location.
    img_dir = tmp_path_factory.mktemp("vision_img")
    image_path = os.path.join(str(img_dir), f"image{ext}")
    with open(image_path, "wb") as f:
        f.write(image_bytes)

    expected_format = _EXT_TO_EXPECTED_FORMAT[ext]

    # Mocked bedrock-runtime client: converse captures kwargs, returns valid resp.
    mock_runtime = MagicMock()
    mock_runtime.converse.return_value = _build_converse_response()

    # boto3.client(...) returns our mock regardless of the requested service.
    with patch.object(llm_client.boto3, "client", return_value=mock_runtime) as mock_factory:
        # Mock_Mode disabled so the real (mocked) Bedrock path is exercised.
        client = LLMClient(mock=False)
        result = client.vision(prompt, image_path)

    # Assert: a converse call was made and we can inspect its request kwargs.
    assert mock_runtime.converse.call_count == 1
    kwargs = mock_runtime.converse.call_args.kwargs

    # 1) Vision_Model id is the configured BEDROCK_VISION_MODEL_ID.
    assert kwargs["modelId"] == config.BEDROCK_VISION_MODEL_ID

    # Locate the single user message content blocks.
    content = kwargs["messages"][0]["content"]

    # 2) The prompt text is present in a text content block.
    text_blocks = [b["text"] for b in content if "text" in b]
    assert prompt in text_blocks

    # 3) An image content block carries the exact file bytes.
    image_blocks = [b["image"] for b in content if "image" in b]
    assert len(image_blocks) == 1
    image_block = image_blocks[0]
    assert image_block["source"]["bytes"] == image_bytes

    # 4) The image block format equals the detected media type.
    assert image_block["format"] == expected_format

    # The extracted/stripped assistant text is returned.
    assert result == "yorum"
