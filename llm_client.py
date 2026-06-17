"""Lokal model soyutlama katmani.

TUM model cagrilari (metin, vision, embedding) bu tek arayuz arkasindadir.
Ajanlar Ollama'yi dogrudan bilmez; sadece LLMClient'i kullanir. Boylece ileride
baska bir lokal sunucuya gecmek tek dosya degisikligidir.

MOCK_LLM=1 ise gercek model yerine cagri-yerinde verilen deterministik 'mock'
metni dondurulur (Ollama yoksa veya hizli test icin).
"""
from __future__ import annotations

import json
import mimetypes
import os
from contextlib import contextmanager
from typing import Sequence

import boto3
import botocore.exceptions

import config

# Bedrock Converse image blocks require a `format` token. When the media type of
# an image cannot be detected, this default is used so the request can still be
# attempted (documented as "no detected media type information was supplied").
_DEFAULT_MEDIA_FORMAT = "png"

# Maps detected MIME subtypes to Bedrock-accepted image `format` tokens.
_MIME_TO_BEDROCK_FORMAT = {
    "png": "png",
    "jpeg": "jpeg",
    "jpg": "jpeg",
    "gif": "gif",
    "webp": "webp",
}


class LLMClient:
    def __init__(
        self,
        region: str | None = None,
        chat_model: str | None = None,
        vision_model: str | None = None,
        embed_model: str | None = None,
        temperature: float | None = None,
        mock: bool | None = None,
    ) -> None:
        # --- AWS Bedrock wiring ---
        self.region = region or config.BEDROCK_REGION
        self.chat_model = chat_model or config.BEDROCK_CHAT_MODEL_ID
        self.vision_model = vision_model or config.BEDROCK_VISION_MODEL_ID
        self.embed_model = embed_model or config.BEDROCK_EMBED_MODEL_ID
        self.temperature = config.LLM_TEMPERATURE if temperature is None else temperature
        self.mock = config.MOCK_LLM if mock is None else mock

        # Lazily-constructed boto3 clients (see _runtime_client/_control_client).
        # Kept as None so mock mode never constructs a client.
        self._runtime = None
        self._control = None

    # ----------------------------------------------------- boto3 client access
    def _runtime_client(self):
        """Lazily construct and cache the bedrock-runtime client.

        No explicit credential kwargs are passed; AWS credentials are resolved
        through the standard credential provider chain. Lazy construction keeps
        mock mode fully offline (no client is created when mock mode is active).
        """
        if self._runtime is None:
            self._runtime = boto3.client("bedrock-runtime", region_name=self.region)
        return self._runtime

    def _control_client(self):
        """Lazily construct and cache the control-plane bedrock client.

        Used for lightweight reachability probes (e.g. list_foundation_models).
        Credentials resolve via the default provider chain; region comes from
        config. Lazy construction avoids client init in mock mode.
        """
        if self._control is None:
            self._control = boto3.client("bedrock", region_name=self.region)
        return self._control

    # ----------------------------------------------------- request building
    def _build_converse_kwargs(self, system: str, user: str, temperature: float) -> dict:
        """Build the keyword args for a text `converse` call.

        Mirrors the Converse request shape from the design: a separate `system`
        prompt list, a single user message, and `inferenceConfig.temperature`.
        """
        return {
            "modelId": self.chat_model,
            "system": [{"text": system}],
            "messages": [{"role": "user", "content": [{"text": user}]}],
            "inferenceConfig": {"temperature": float(temperature)},
        }

    def _build_vision_kwargs(self, prompt: str, image_bytes: bytes,
                             media_format: str) -> dict:
        """Build the keyword args for a multimodal `converse` call.

        The user message carries a text block followed by an image content block
        with the detected (or default) format and the raw image bytes.
        """
        return {
            "modelId": self.vision_model,
            "messages": [{
                "role": "user",
                "content": [
                    {"text": prompt},
                    {"image": {"format": media_format,
                               "source": {"bytes": image_bytes}}},
                ],
            }],
            "inferenceConfig": {"temperature": 0.0},
        }

    # ----------------------------------------------------- response parsing
    @staticmethod
    def _extract_converse_text(response: dict) -> str:
        """Pull the assistant text out of a Converse response, stripped.

        Raises `KeyError`/`IndexError`/`TypeError` if the expected structure is
        absent; those are re-tagged with the operation name by the error wrapper.
        """
        return response["output"]["message"]["content"][0]["text"].strip()

    @staticmethod
    def _build_titan_body(text: str) -> str:
        """Serialize the Titan InvokeModel request body to a JSON string."""
        return json.dumps({"inputText": text})

    @staticmethod
    def _extract_titan_embedding(response_body) -> list[float]:
        """Parse a Titan InvokeModel response body and return the embedding.

        `response_body` may be a dict or a JSON string/bytes. Raises on missing
        structure so the error wrapper can re-tag it with the operation name.
        """
        if isinstance(response_body, (str, bytes, bytearray)):
            response_body = json.loads(response_body)
        return response_body["embedding"]

    # --------------------------------------------------- media-type detection
    @staticmethod
    def _detect_media_format(image_path: str) -> str:
        """Return a Bedrock image format token for an image path.

        Uses stdlib `mimetypes.guess_type` (with content sniffing fallback when
        available) to map the file to `png`/`jpeg`/`gif`/`webp`. Falls back to
        the configured default (`png`) when the media type is undetectable.
        """
        mime, _ = mimetypes.guess_type(image_path)
        subtype = mime.split("/", 1)[1].lower() if mime and "/" in mime else None

        if subtype is None:
            # Content-sniffing fallback (stdlib `imghdr` where available).
            try:
                import imghdr

                subtype = imghdr.what(image_path)
            except Exception:
                subtype = None

        return _MIME_TO_BEDROCK_FORMAT.get(subtype, _DEFAULT_MEDIA_FORMAT)

    # ----------------------------------------------------- error wrapping
    @contextmanager
    def _bedrock_operation(self, operation: str):
        """Tag Bedrock/parse failures with the operation name (chat/vision/embed).

        - `ClientError` -> RuntimeError naming the operation and Bedrock error code
        - missing/partial credentials -> RuntimeError stating credentials unavailable
        - parse failures (KeyError/IndexError/TypeError) -> RuntimeError naming op
        """
        try:
            yield
        except botocore.exceptions.ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "Unknown")
            raise RuntimeError(
                f"Bedrock {operation} operation failed (error code: {code})"
            ) from exc
        except (botocore.exceptions.NoCredentialsError,
                botocore.exceptions.PartialCredentialsError) as exc:
            raise RuntimeError(
                f"Bedrock {operation} operation failed: AWS credentials are unavailable"
            ) from exc
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(
                f"Bedrock {operation} operation returned an unparseable response"
            ) from exc

    # ------------------------------------------------------------------ chat
    def chat(self, system: str, user: str, *, mock: str | None = None,
             temperature: float | None = None) -> str:
        """Metin tabanli sohbet/akil yurutme cagrisi (AWS Bedrock Converse)."""
        if self.mock:
            return mock if mock is not None else "[MOCK] " + user[:200]
        resolved_temperature = self.temperature if temperature is None else temperature
        kwargs = self._build_converse_kwargs(system, user, resolved_temperature)
        with self._bedrock_operation("chat"):
            response = self._runtime_client().converse(**kwargs)
            return self._extract_converse_text(response)

    # ---------------------------------------------------------------- vision
    def vision(self, prompt: str, image_path: str, *, mock: str | None = None) -> str:
        """Goruntu yorumlama (AWS Bedrock Converse multimodal).

        Mock modu once kisa devre yapar (dosya okumadan). Aksi halde, herhangi
        bir AWS cagrisindan once dosya yolunun varligi dogrulanir; eksikse yol
        bilgisini iceren bir `FileNotFoundError` firlatilir (Gereksinim 2.4).
        """
        if self.mock:
            return mock if mock is not None else "[MOCK] goruntu yorumu"
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"Goruntu dosyasi bulunamadi: {image_path}")
        with open(image_path, "rb") as f:
            image_bytes = f.read()
        media_format = self._detect_media_format(image_path)
        kwargs = self._build_vision_kwargs(prompt, image_bytes, media_format)
        with self._bedrock_operation("vision"):
            response = self._runtime_client().converse(**kwargs)
            return self._extract_converse_text(response)

    # ------------------------------------------------------------- embeddings
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Metin embedding'leri uretir (AWS Bedrock InvokeModel, Titan).

        Bos dizi icin Bedrock cagrisi yapmadan `[]` doner (Gereksinim 3.4).
        Mock modunda uzunluk tabanli deterministik vektorler doner (ayni girdi
        icin ayni cikti — Gereksinim 5.3). Aksi halde Titan modeli her metin
        icin bir kez cagrilir ve vektorler girdi sirasini koruyarak toplanir.
        """
        if not texts:
            return []
        if self.mock:
            # Deterministik sahte embedding (uzunluk tabanli) — sadece test icin.
            return [[float(len(t) % 7), float(len(t) % 13), float(len(t) % 5)] for t in texts]
        out: list[list[float]] = []
        for t in texts:
            body = self._build_titan_body(t)
            with self._bedrock_operation("embed"):
                response = self._runtime_client().invoke_model(
                    modelId=self.embed_model, body=body
                )
                out.append(self._extract_titan_embedding(response["body"].read()))
        return out

    # --------------------------------------------------------------- health
    def health(self) -> bool:
        """Bedrock backend'inin erisilebilir olup olmadigini bildirir.

        Mock modunda istemci olusturmadan `True` doner (Gereksinim 4.4). Aksi
        halde hafif bir erisilebilirlik probu olarak `list_foundation_models`
        cagrilir; basarida `True`, herhangi bir istisnada `False` doner
        (Gereksinim 4.1, 4.2, 4.3). Saglik kontratinin bir boolean olmasi
        gerektigi icin genis bir `except` ile asla istisna firlatmaz.
        """
        if self.mock:
            return True
        try:
            self._control_client().list_foundation_models()
            return True
        except Exception:
            return False


# Modul seviyesinde tekil ornek (paylasilan)
client = LLMClient()
