"""Goruntu ajani (KOSULLU).

Yalnizca sensor guveni DUSUKSE cagrilir. Lokal vision modeliyle (llama3.2-vision)
operatör fotografini yorumlar, gorunur arizayi (orn. yag sizintisi, rulman asinmasi)
metne dokup kok-neden ajanina ek kanit saglar.

MCP araci KULLANMAZ (lokal vision modeli, llm_client.vision).
"""
from __future__ import annotations

from orchestrator.state import AgentContext, FaultState, logline

AGENT = "vision"

PROMPT = (
    "Bu bir üretim hattı makinesinin yakın çekim bakım fotoğrafı. "
    "Görüntüde BÜYÜK SARI HARFLERLE yazılmış bir arıza etiketi var; ÖNCE o yazıyı "
    "harfi harfine oku (etiket İngilizce karaktersiz yazılmış olabilir: "
    "'YAG SIZINTISI' veya 'RULMAN ASINMASI'). "
    "Okuduğun etikete göre tespit edilen arıza belirtisini tek cümlede, düzgün Türkçe "
    "(ç, ğ, ı, ö, ş, ü karakterleriyle) yaz. "
    "Cevabını şu kalıpla ver: 'Tespit edilen arıza: <belirti>.'"
)


def make_node(ctx: AgentContext):
    async def node(state: FaultState) -> dict:
        image_path = state.get("image_path")
        log: list[str] = []

        if not image_path:
            # Guven dusuk ama gorsel yoksa yine de devam (savunmaci)
            log.append(logline(AGENT, "Gorsel yok; goruntu yorumu yapilamadi", "warn"))
            return {"vision_result": None, "log": log}

        log.append(logline(AGENT, f"Lokal vision modeli ile foto inceleniyor: {image_path}", "call"))
        # Demo gorseli dosya adina gore deterministik mock (Ollama yoksa)
        fname = image_path.lower()
        mock = ("Tespit edilen arıza: robot kolu redüktöründe belirgin yağ sızıntısı görünüyor."
                if "reducer" in fname or "_b_" in fname else
                "Tespit edilen arıza: pres yatağı rulmanında rulman aşınması / çapaklanma görünüyor."
                if "bearing" in fname or "_c_" in fname else
                "Tespit edilen arıza: görüntüde bir arıza belirtisi görünüyor.")
        finding = ctx.llm.vision(PROMPT, image_path, mock=mock)

        log.append(logline(AGENT, f"Vision bulgusu: {finding}", "result"))
        return {
            "vision_result": {"image_path": image_path, "finding": finding},
            "log": log,
        }

    return node
