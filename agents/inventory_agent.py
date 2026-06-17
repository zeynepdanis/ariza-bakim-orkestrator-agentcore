"""Stok ajani (KOSULLU).

Yalnizca cozum PARCA gerektiriyorsa cagrilir. inventory MCP server'a baglanir.
Stokta yoksa OTOMATIK siparis VERMEZ; sadece TASLAK tedarik talebi hazirlar.

Iki mod (config.AGENT_MODE):
  - "react"  : LLM'e inventory MCP araclari BAGLANIR; LLM check/draft cagrilarini
               kendisi yapar (ReAct). Eksik adim olursa guvenlik agi tamamlar.
  - "direct" : Ajan araclari deterministik cagirir.

Bagli MCP server: inventory  (check_inventory, create_procurement_request)
"""
from __future__ import annotations

from agents.react_runner import pick, run_react
from orchestrator.state import AgentContext, FaultState, logline

AGENT = "inventory"

SYSTEM = (
    "Sen bir uretim hatti DEPO/STOK ajanisin ve sana stok MCP araclari baglandi. "
    "Gorevin: verilen HER parca kodu icin once `check_inventory` ile stok durumunu kontrol et. "
    "Bir parcanin qty_on_hand degeri 0 ise (stokta yoksa) o parca icin `create_procurement_request` "
    "ile 1 adetlik TASLAK tedarik talebi olustur. Stokta olan parcalar icin tedarik talebi ACMA. "
    "Tum gerekli arac cagrilarini yap, sonra durumu tek paragrafta Turkce ozetle. "
    "Asla gercek siparis vermezsin; sadece taslak."
)


async def _react(ctx: AgentContext, state: FaultState) -> dict:
    parts = state.get("parts_needed", [])
    fault = state.get("root_cause", {}).get("fault_code", "")
    log: list[str] = [logline(AGENT, f"ReAct modu — inventory MCP araclari LLM'e baglandi ({parts})", "call")]

    user = (f"Gereken parca kodlari: {parts}. Arıza kodu: {fault}. "
            f"Her parcayi kontrol et; stokta olmayan icin taslak tedarik talebi olustur.")
    out = await run_react(ctx, "inventory", SYSTEM, user)

    for inv in out["invocations"]:
        log.append(logline(AGENT, f"[LLM] {inv['name']}({inv['args']}) cagrildi", "mcp"))

    # --- transcript'ten durumu yeniden kur + guvenlik agi ---
    checked = {}
    for inv in pick(out["invocations"], "check_inventory"):
        r = inv["result"]
        if isinstance(r, dict) and r.get("part_code"):
            checked[r["part_code"].upper()] = r
    proc_calls = pick(out["invocations"], "create_procurement_request")
    procurement = next((p["result"] for p in proc_calls if isinstance(p["result"], dict)), None)

    results = []
    for code in parts:
        inv = checked.get(code.upper())
        if inv is None:
            # GUVENLIK AGI: LLM bu parcayi kontrol etmemis -> deterministik kontrol
            inv = await ctx.hub.call("inventory", "check_inventory", part_code=code)
            log.append(logline(AGENT, f"(guvenlik agi) check_inventory({code}) LLM tarafindan atlanmis; tamamlandi", "warn"))
        results.append(inv)
        log.append(logline(AGENT, f"{code}: qty={inv.get('qty_on_hand')}, stokta={inv.get('in_stock')}", "result"))

        if not inv.get("in_stock") and procurement is None:
            # GUVENLIK AGI: stokta yok ama LLM tedarik talebi acmamis
            procurement = await ctx.hub.call(
                "inventory", "create_procurement_request",
                part_code=code, qty=1, reason=f"{fault} icin gerekli")
            log.append(logline(AGENT, f"(guvenlik agi) {code} stokta yok; TASLAK tedarik talebi olusturuldu", "warn"))

    if procurement:
        log.append(logline(AGENT, f"TASLAK tedarik talebi: {procurement.get('part_code')} "
                                  f"(status={procurement.get('status')}, onay bekliyor)", "decision"))
    else:
        log.append(logline(AGENT, "Tum parcalar stokta -> depodan alinacak", "decision"))

    return {"inventory_result": results, "procurement": procurement, "log": log}


async def _direct(ctx: AgentContext, state: FaultState) -> dict:
    log: list[str] = [logline(AGENT, "Direct modu — MCP araclari deterministik cagriliyor", "call")]
    parts = state.get("parts_needed", [])
    results, procurement = [], None
    for code in parts:
        inv = await ctx.hub.call("inventory", "check_inventory", part_code=code)
        log.append(logline(AGENT, f"inventory.check_inventory({code}) -> qty={inv.get('qty_on_hand')}, "
                                  f"stokta={inv.get('in_stock')}", "mcp"))
        results.append(inv)
        if not inv.get("in_stock"):
            draft = await ctx.hub.call("inventory", "create_procurement_request", part_code=code, qty=1,
                                       reason=f"{state.get('root_cause',{}).get('fault_code','')} icin gerekli")
            log.append(logline(AGENT, f"inventory.create_procurement_request({code}) -> "
                                      f"status={draft.get('status')} (onay bekliyor)", "mcp"))
            procurement = draft
            log.append(logline(AGENT, f"{code} STOKTA YOK -> TASLAK tedarik (otomatik siparis YOK)", "decision"))
        else:
            log.append(logline(AGENT, f"{code} STOKTA VAR ({inv.get('location')}) -> depodan", "decision"))
    return {"inventory_result": results, "procurement": procurement, "log": log}


def make_node(ctx: AgentContext):
    async def node(state: FaultState) -> dict:
        if ctx.mode == "react":
            return await _react(ctx, state)
        return await _direct(ctx, state)
    return node
