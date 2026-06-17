"""Uctan uca calistirma giris noktasi.

Kullanim:
    python main.py A        # tek vaka
    python main.py B
    python main.py C
    python main.py all      # 3 vakayi da sirayla

Her adimi loglar: hangi ajan cagrildi/atlandi + neden, hangi MCP araci cagrildi.
Tum modeller LOKAL (Ollama). MOCK_LLM=1 ile modelsiz (deterministik) de calisir.
"""
from __future__ import annotations

import asyncio
import sys

import config
from llm_client import client as llm
from mcp_client import MCPToolHub
from orchestrator.graph import build_graph
from orchestrator.state import AgentContext
from pipeline import CASES

BAR = "=" * 78


def _print_summary(state: dict) -> None:
    rc = state.get("root_cause", {})
    wo = state.get("work_order", {})
    proc = state.get("procurement")
    vision = state.get("vision_result")
    inv = state.get("inventory_result", [])

    print("\n" + "-" * 78)
    print(f"OZET — Vaka {state['case_id']}: {state.get('title','')}")
    print("-" * 78)
    print(f"  Sensor guven skoru : {state.get('confidence'):.2f}  (esik {config.CONFIDENCE_THRESHOLD})")
    print(f"  Goruntu ajani      : {'CALISTI -> ' + vision['finding'] if vision else 'ATLANDI (guven yuksek)'}")
    print(f"  Hata kodu          : {rc.get('fault_code')}")
    print(f"  Kok neden          : {rc.get('cause')}")
    print(f"  Cozum              : {rc.get('solution')}")
    if inv:
        for i in inv:
            print(f"  Stok [{i.get('part_code')}] : qty={i.get('qty_on_hand')} stokta={i.get('in_stock')}")
        if proc:
            print(f"  Tedarik talebi     : {proc.get('status').upper()} (onay bekliyor) "
                  f"{proc.get('part_code')} x{proc.get('qty')}")
        else:
            print(f"  Tedarik            : gerekmedi (parca depodan)")
    else:
        print(f"  Stok ajani         : ATLANDI (parca gerekmiyor)")
    print(f"  Is emri            : {wo.get('work_order_id')} [{wo.get('status')}] "
          f"-> {(wo.get('assigned_to') or {}).get('name','atanmadi')}")
    print(f"  PDF rapor          : {state.get('report_path')}")
    notif = state.get("notifications", {})
    print(f"  Bildirim           : email={notif.get('email',{}).get('status')} / "
          f"slack={notif.get('slack',{}).get('status')} (GONDERILMEDI - taslak)")
    print("-" * 78)


async def run_case(graph, case_key: str) -> dict:
    case = CASES[case_key]
    print("\n" + BAR)
    print(f"VAKA {case_key}: {case['title']}")
    print(BAR)
    initial = {**case, "log": [], "skipped": []}
    final = await graph.ainvoke(initial)
    _print_summary(final)
    return final


async def amain(which: str) -> None:
    if not llm.health():
        print("⚠  Ollama'ya ulasilamadi (http://localhost:11434).")
        print("   Modelleri cekip Ollama'yi baslatin ya da MOCK_LLM=1 ile calistirin.")
        print("   Devam ediliyor (MOCK degilse model cagrilari hata verebilir)...\n")

    async with MCPToolHub() as hub:
        print(f"MCP server'lar bagli: {hub.servers()}")
        print(f"MCP backend: {config.MCP_BACKEND.upper()}  |  AgentCore (bulut) bagli: {hub.cloud_servers() or 'YOK'}")
        if hub.cloud_errors:
            print(f"  (bulut baglanmayan: {hub.cloud_errors})")
        for srv, routes in hub.routing().items():
            cloud = [t for t, w in routes.items() if w == "cloud"]
            if cloud:
                print(f"  [{srv}] BULUTTAN: {cloud}")
        print(f"Arac-kullanan ajan modu (stok/aksiyon): {config.AGENT_MODE.upper()}")
        ctx = AgentContext(hub=hub, llm=llm, confidence_threshold=config.CONFIDENCE_THRESHOLD,
                           mode=config.AGENT_MODE)
        graph = build_graph(ctx)

        keys = ["A", "B", "C"] if which == "all" else [which]
        for k in keys:
            await run_case(graph, k)


def main() -> None:
    which = (sys.argv[1] if len(sys.argv) > 1 else "all").upper()
    if which != "ALL" and which not in CASES:
        print(f"Gecersiz vaka: {which}. Secenekler: A, B, C, all")
        sys.exit(1)
    asyncio.run(amain("all" if which == "ALL" else which))


if __name__ == "__main__":
    main()
