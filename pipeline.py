"""Paylasilan vaka tanimlari + tek-vaka calistirma yardimcisi.

Hem main.py (CLI) hem app.py (Streamlit) bunu kullanir.
"""
from __future__ import annotations

import config
from llm_client import client as llm
from mcp_client import MCPToolHub
from orchestrator.graph import build_graph
from orchestrator.state import AgentContext

# --------------------------------------------------------------------------
# 3 tutarli demo vakasi
# --------------------------------------------------------------------------
CASES = {
    "A": {
        "case_id": "A",
        "title": "Konveyör motoru dengesizliği (sensör net)",
        "asset": "Konveyör tahrik motoru",   # sensorun bagli oldugu makine (bilinir)
        "sensor_csv": str(config.SENSOR_DIR / "case_A.csv"),
        "image_path": None,  # gorsel yok; sensor guveni yuksek olacak
    },
    "B": {
        "case_id": "B",
        "title": "Robot kolu redüktörü titreşimi (multimodal, parça stokta)",
        "asset": "Robot kolu redüktörü",
        "sensor_csv": str(config.SENSOR_DIR / "case_B.csv"),
        # Goruntu artik KULLANICI tarafindan yuklenir (bkz. server/api.py). Demo testi
        # icin bu hazir gorsel CLI'da (main.py) referans olarak kullanilir.
        "image_path": str(config.IMAGE_DIR / "case_B_robot_reducer.png"),
    },
    "C": {
        "case_id": "C",
        "title": "Pres yatağı ısınması (multimodal, parça tedarik)",
        "asset": "Pres yatağı",
        "sensor_csv": str(config.SENSOR_DIR / "case_C.csv"),
        "image_path": str(config.IMAGE_DIR / "case_C_press_bearing.png"),
    },
}

# run_single icin "CASES'teki on-tanimli gorseli kullan" anlamina gelen sentinel.
_USE_CASE_IMAGE = object()


def sensor_gate(case_key: str) -> dict:
    """Sadece sinyal analizi yapip goruntu gerekip gerekmedigine karar verir (LLM YOK).

    Web akisinda once bu cagrilir: guven dusukse kullanicidan FOTOGRAF istenir,
    yuksekse akis dogrudan devam eder. Hizli ve deterministiktir.
    """
    from agents.sensor_agent import _analyze  # lokal import (numpy/pandas yuku)
    feats = _analyze(CASES[case_key]["sensor_csv"])
    conf = feats["confidence"]
    return {
        "confidence": conf,
        "threshold": config.CONFIDENCE_THRESHOLD,
        "vision_needed": conf < config.CONFIDENCE_THRESHOLD,
        "sensor": feats,
    }


async def run_single(case_key: str, mode: str | None = None,
                     image_path: object = _USE_CASE_IMAGE) -> dict:
    """Tek bir vakayi uctan uca calistirir, nihai state'i doner.

    image_path:
        _USE_CASE_IMAGE (varsayilan) -> CASES'teki on-tanimli gorseli kullan (CLI).
        None                          -> gorselsiz calis (yuksek guven; goruntu atlanir).
        "<dosya yolu>"                -> kullanicinin yukledigi gorseli kullan (web).
    Kendi MCP oturumunu acar/kapatir; UI ve testler icin uygundur.
    """
    mode = (mode or config.AGENT_MODE).lower()
    case = CASES[case_key]
    img = case.get("image_path") if image_path is _USE_CASE_IMAGE else image_path
    async with MCPToolHub() as hub:
        ctx = AgentContext(hub=hub, llm=llm,
                           confidence_threshold=config.CONFIDENCE_THRESHOLD, mode=mode)
        graph = build_graph(ctx)
        initial = {**case, "image_path": img, "log": [], "skipped": []}
        return await graph.ainvoke(initial)
