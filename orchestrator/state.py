"""Orkestrasyon paylasilan durumu (LangGraph state) ve ajan baglami.

`log` ve `skipped` alanlari operator.add reducer ile birikir: her ajan kendi
gunluk satirlarini dondurur, LangGraph bunlari birlestirir.
"""
from __future__ import annotations

import operator
from dataclasses import dataclass
from typing import Annotated, Any, TypedDict


class FaultState(TypedDict, total=False):
    # --- girdi ---
    case_id: str
    title: str
    asset: str                      # sensorun bagli oldugu varlik/makine (bilinir)
    sensor_csv: str
    image_path: str | None          # None ise gorsel yok

    # --- sensor ajani ---
    sensor_summary: dict
    confidence: float
    vision_needed: bool

    # --- goruntu ajani (kosullu) ---
    vision_result: dict | None

    # --- kok neden ajani (RAG) ---
    root_cause: dict
    rag_hits: list[dict]

    # --- stok ajani (kosullu) ---
    parts_needed: list[str]
    inventory_result: list[dict]
    procurement: dict | None

    # --- aksiyon ajani ---
    work_order: dict

    # --- raporlama ajani ---
    report_path: str

    # --- bildirim ajani ---
    notifications: dict

    # --- gunluk ---
    log: Annotated[list[str], operator.add]
    skipped: Annotated[list[str], operator.add]


@dataclass
class AgentContext:
    """Ajanlara enjekte edilen baglam: MCP hub + LLM client + esik + mod."""
    hub: Any                  # MCPToolHub
    llm: Any                  # LLMClient
    confidence_threshold: float
    mode: str = "react"       # "react" | "direct" (arac-kullanan ajanlar icin)


# ---------------------------------------------------------------------------
# Konsol gunlugu yardimcisi
# ---------------------------------------------------------------------------
_TAGS = {
    "info": "  •",
    "mcp": "  🔌 MCP",
    "skip": "  ⏭  ATLANDI",
    "call": "  ▶  CAGRILDI",
    "decision": "  🔀 KARAR",
    "result": "  ✓",
    "warn": "  ⚠",
}


def logline(agent: str, msg: str, kind: str = "info") -> str:
    """Canli yazdirir ve state['log']'a eklenecek satiri doner."""
    tag = _TAGS.get(kind, "  •")
    line = f"[{agent:<12}]{tag} {msg}"
    print(line, flush=True)
    return line
