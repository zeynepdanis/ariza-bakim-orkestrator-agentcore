"""Kok neden ajani.

Sensor + (varsa) goruntu bulgularindan bir sorgu kurar, docs MCP server'i uzerinden
RAG ile lokal manuel + gecmis kayitlarda arar, en alakali bolumu bulur. Hata kodu,
cozum, gereken parca, oncelik ve yetkinlik bilgisini bolumden DETERMINISTIK olarak
cikarir (demo tutarliligi icin); ardindan LLM ile okunakli bir kok-neden aciklamasi yazar.

Bagli MCP server: docs  (search_manuals, lookup_fault_code)
"""
from __future__ import annotations

import re

from orchestrator.state import AgentContext, FaultState, logline

AGENT = "root_cause"

_PART_RE = re.compile(r"[A-Z]{2,}(?:-[A-Z0-9]+)+")


def _field(text: str, label: str) -> str:
    # Bir sonraki kalin etikete (**) veya satir sonuna kadar yakala; ayni satirda
    # birden cok alan olabilir (orn. "... **Oncelik:** orta. **Gereken yetkinlik:** ...").
    m = re.search(rf"{label}:\**\s*([^\n*]+)", text, re.IGNORECASE)
    return m.group(1).strip().rstrip(".").strip() if m else ""


def _extract(section_text: str) -> dict:
    fault_code_m = re.search(r"Hata\s+Kodu:\s*([A-Z0-9\-]+)", section_text, re.IGNORECASE)
    fault_code = fault_code_m.group(1) if fault_code_m else "UNKNOWN"

    parts_line = _field(section_text, "Gereken parça")
    parts: list[str] = []
    if "YOK" not in parts_line.upper():
        parts = _PART_RE.findall(parts_line)

    sure_m = re.search(r"Tahmini süre:\**\s*(\d+)", section_text)
    est_minutes = int(sure_m.group(1)) if sure_m else 60

    return {
        "fault_code": fault_code,
        "unit": _field(section_text, "Birim"),
        "meaning": _field(section_text, "Anlam"),
        "cause": _field(section_text, "Kök neden"),
        "solution": _field(section_text, "Çözüm"),
        "parts": parts,
        "priority": _field(section_text, "Öncelik") or "orta",
        "required_skill": (_field(section_text, "Gereken yetkinlik") or "").split(",")[0].strip(),
        "estimated_minutes": est_minutes,
    }


def make_node(ctx: AgentContext):
    async def node(state: FaultState) -> dict:
        log: list[str] = []
        sensor = state.get("sensor_summary", {})
        vision = state.get("vision_result")

        # Sorgu: sensorun bagli oldugu makine (bilinen varlik) + anomali + (varsa) goruntu.
        # Varlik kimligi sorguyu dogru manuel bolumune demirler (makineler arasi karismayi onler).
        query_parts = [state.get("asset", ""), sensor.get("anomaly_hint", "")]
        if vision and vision.get("finding"):
            query_parts.append(vision["finding"])
        query = " ".join(p for p in query_parts if p).strip() or "ariza"

        log.append(logline(AGENT, f"RAG sorgusu (docs MCP): \"{query[:70]}\"", "call"))
        res = await ctx.hub.call("docs", "search_manuals", query=query, k=4)
        log.append(logline(AGENT, "docs.search_manuals cagrildi (lokal RAG)", "mcp"))
        hits = res.get("hits", [])
        if not hits:
            log.append(logline(AGENT, "RAG sonuc bulamadi", "warn"))
            return {"root_cause": {}, "rag_hits": [], "parts_needed": [], "log": log}

        # Yapilandirilmis cozum/parca bilgisi MANUEL bolumlerindedir; gecmis kayit
        # daha yuksek skor alsa bile cikarim icin manuel bolumunu tercih et.
        manual_hits = [h for h in hits
                       if "Hata Kodu" in h["text"] and re.search(r"Gereken parça", h["text"], re.IGNORECASE)]
        top = manual_hits[0] if manual_hits else hits[0]
        if manual_hits and top is not hits[0]:
            log.append(logline(AGENT, f"(En yuksek skorlu kayit gecmis log; cikarim icin manuel "
                                      f"bolumu secildi: {top['title']})", "info"))
        log.append(logline(AGENT, f"En alakali bolum: {top['title']} (skor={top.get('score')})", "result"))
        rc = _extract(top["text"])

        # LLM ile okunakli kok-neden aciklamasi
        explanation = ctx.llm.chat(
            system=("Sen kıdemli bir bakım mühendisisin. Kısa, net ve doğru Türkçe yaz. "
                    "Türkçe karakterleri (ç, ğ, ı, İ, ö, ş, ü) eksiksiz ve doğru kullan."),
            user=(
                f"Birim: {rc['unit']}. Hata kodu: {rc['fault_code']}.\n"
                f"Sensör anomalisi: {sensor.get('anomaly_hint')}.\n"
                f"Görüntü bulgusu: {vision['finding'] if vision else 'yok'}.\n"
                f"Manuel kök neden: {rc['cause']}.\n"
                f"Önerilen çözüm: {rc['solution']}.\n"
                "2-3 cümlede kök nedeni ve çözümü açıkla."
            ),
            mock=f"{rc['cause']} Çözüm: {rc['solution']}",
        )
        rc["explanation"] = explanation

        log.append(logline(AGENT, f"Hata kodu={rc['fault_code']} | cozum={rc['solution']}", "result"))
        if rc["parts"]:
            log.append(logline(AGENT, f"Gereken parca(lar): {rc['parts']} -> stok ajani tetiklenecek", "decision"))
        else:
            log.append(logline(AGENT, "Parca gerekmiyor -> stok ajani atlanacak", "decision"))

        return {
            "root_cause": rc,
            "rag_hits": hits,
            "parts_needed": rc["parts"],
            "log": log,
        }

    return node
