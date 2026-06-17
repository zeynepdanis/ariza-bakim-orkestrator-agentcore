"""Docs / Manuel MCP Server (lokal, stdio).

RAG'i MCP arkasina koyar: lokal manuel + gecmis ariza kayitlarini lokal embedding
ile arar. Internet yok. Arayuz standart MCP — gercek dokuman sistemine takilabilir.

Araclar:
  - search_manuals(query, k?)   -> en alakali bolum(ler)
  - lookup_fault_code(code)     -> belirli hata kodu kaydi

Kok neden ajani bu server'a baglanir.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from rag.retriever import retriever  # noqa: E402

mcp = FastMCP("docs")


@mcp.tool()
def search_manuals(query: str, k: int = 3) -> dict:
    """Manuel + gecmis kayitlarda lokal RAG ile arama yapar.

    Donen: hits listesi (text, source, title, score).
    """
    hits = retriever.search(query, k=k)
    return {"query": query, "k": k, "hits": hits}


@mcp.tool()
def lookup_fault_code(code: str) -> dict:
    """Belirli bir hata kodunu (orn. ROB-RED-VIB-02) manuelde arar."""
    hits = retriever.search(f"Hata Kodu {code}", k=2)
    # kod gecen bolumu one al
    exact = [h for h in hits if code.upper() in h["text"].upper()]
    chosen = exact[0] if exact else (hits[0] if hits else None)
    return {"code": code, "found": chosen is not None, "record": chosen}


if __name__ == "__main__":
    # baslangicta indeksi kur (lokal embedding) — ilk cagri yavas olmasin
    try:
        backend = retriever.build()
        print(f"[docs_mcp] RAG indeksi hazir (backend={backend})", file=sys.stderr)
    except Exception as e:  # pragma: no cover
        print(f"[docs_mcp] RAG build uyarisi: {e}", file=sys.stderr)
    mcp.run(transport="stdio")
