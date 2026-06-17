"""Aksiyon ajani.

Is emri acar ve uygun teknisyeni atar. workorder MCP server'a baglanir.

Iki mod (config.AGENT_MODE):
  - "react"  : LLM'e workorder MCP araclari BAGLANIR; LLM create_work_order /
               list_technicians / assign_technician cagrilarini kendisi yapar.
               Eksik adim olursa guvenlik agi tamamlar.
  - "direct" : Ajan araclari deterministik cagirir.

Bagli MCP server: workorder  (create_work_order, list_technicians, assign_technician)
"""
from __future__ import annotations

from agents.react_runner import pick, run_react
from orchestrator.state import AgentContext, FaultState, logline

AGENT = "action"

SYSTEM = (
    "Sen bir bakım AKSİYON ajanısın ve sana iş-emri MCP araçları bağlandı. "
    "Sırasıyla şunu yap: (1) `create_work_order`'ı YALNIZCA BİR KEZ çağırarak bir iş emri aç "
    "(birim, hata kodu, açıklama, öncelik, gereken yetkinlik, parçalar [string listesi], tahmini süre). "
    "(2) `list_technicians` ile gereken yetkinlikteki teknisyenleri getir. (3) MÜSAİT (available=true) "
    "ilk teknisyeni `assign_technician` ile (1)'de dönen work_order_id'ye ata. "
    "create_work_order'ı tekrar çağırma. Sonunda kısa bir Türkçe özet ver. "
    "Türkçe karakterleri (ç, ğ, ı, İ, ö, ş, ü) eksiksiz ve doğru kullan."
)


def _wo_from(invocations: list[dict]) -> dict | None:
    create = pick(invocations, "create_work_order")
    assign = pick(invocations, "assign_technician")
    wo = None
    for c in create:
        if isinstance(c["result"], dict) and c["result"].get("work_order_id"):
            wo = c["result"]
    for a in assign:
        r = a["result"]
        if isinstance(r, dict) and r.get("ok") and r.get("work_order"):
            wo = r["work_order"]
    return wo


async def _react(ctx: AgentContext, state: FaultState) -> dict:
    rc = state.get("root_cause", {})
    proc = state.get("procurement")
    log: list[str] = [logline(AGENT, "ReAct modu — workorder MCP araclari LLM'e baglandi", "call")]

    desc = rc.get("solution", "Bakım aksiyonu")
    if proc:
        desc += " (NOT: gerekli parça tedarik onayı bekliyor)"
    user = (
        f"Birim: {rc.get('unit')}. Hata kodu: {rc.get('fault_code')}. "
        f"Açıklama: {desc}. Öncelik: {rc.get('priority')}. "
        f"Gereken yetkinlik: {rc.get('required_skill')}. Parçalar: {state.get('parts_needed', [])}. "
        f"Tahmini süre (dk): {rc.get('estimated_minutes')}. "
        f"İş emri aç, uygun müsait teknisyeni bul ve ata."
    )
    out = await run_react(ctx, "workorder", SYSTEM, user)
    for inv in out["invocations"]:
        log.append(logline(AGENT, f"[LLM] {inv['name']}({inv['args']}) cagrildi", "mcp"))

    wo = _wo_from(out["invocations"])

    # GUVENLIK AGI: is emri olusmamissa deterministik olustur
    if not wo:
        wo = await ctx.hub.call(
            "workorder", "create_work_order", unit=rc.get("unit", "Bilinmeyen"),
            fault_code=rc.get("fault_code", "UNKNOWN"), description=desc,
            priority=rc.get("priority", "orta"), required_skill=rc.get("required_skill", ""),
            parts=state.get("parts_needed", []), estimated_minutes=rc.get("estimated_minutes", 60))
        log.append(logline(AGENT, "(guvenlik agi) is emri LLM tarafindan acilmadi; tamamlandi", "warn"))

    # GUVENLIK AGI: teknisyen atanmamissa ata
    if not wo.get("assigned_to"):
        techs = await ctx.hub.call("workorder", "list_technicians", skill=rc.get("required_skill", ""))
        avail = [t for t in techs["technicians"] if t.get("available")]
        if avail:
            asg = await ctx.hub.call("workorder", "assign_technician",
                                     work_order_id=wo["work_order_id"], tech_id=avail[0]["id"])
            wo = asg.get("work_order", wo)
            log.append(logline(AGENT, f"(guvenlik agi) teknisyen atandi: {avail[0]['name']}", "warn"))

    who = (wo.get("assigned_to") or {}).get("name", "atanmadi")
    log.append(logline(AGENT, f"Is emri {wo.get('work_order_id')} [{wo.get('status')}] -> {who}", "result"))
    return {"work_order": wo, "log": log}


async def _direct(ctx: AgentContext, state: FaultState) -> dict:
    log: list[str] = [logline(AGENT, "Direct modu — MCP araclari deterministik cagriliyor", "call")]
    rc = state.get("root_cause", {})
    proc = state.get("procurement")
    desc = rc.get("solution", "Bakım aksiyonu")
    if proc:
        desc += " (NOT: gerekli parça tedarik onayı bekliyor)"

    wo = await ctx.hub.call(
        "workorder", "create_work_order", unit=rc.get("unit", "Bilinmeyen birim"),
        fault_code=rc.get("fault_code", "UNKNOWN"), description=desc,
        priority=rc.get("priority", "orta"), required_skill=rc.get("required_skill", ""),
        parts=state.get("parts_needed", []), estimated_minutes=rc.get("estimated_minutes", 60))
    log.append(logline(AGENT, f"workorder.create_work_order -> {wo['work_order_id']} "
                              f"(oncelik={wo['priority']})", "mcp"))
    skill = rc.get("required_skill", "")
    techs_res = await ctx.hub.call("workorder", "list_technicians", skill=skill)
    log.append(logline(AGENT, f"workorder.list_technicians(skill='{skill}') -> {techs_res['count']} aday", "mcp"))
    available = [t for t in techs_res["technicians"] if t.get("available")]
    if available:
        chosen = available[0]
        asg = await ctx.hub.call("workorder", "assign_technician",
                                 work_order_id=wo["work_order_id"], tech_id=chosen["id"])
        log.append(logline(AGENT, f"workorder.assign_technician -> {chosen['name']} ({chosen['id']})", "mcp"))
        wo = asg.get("work_order", wo)
        log.append(logline(AGENT, f"Is emri {wo['work_order_id']} ATANDI: {chosen['name']}", "result"))
    else:
        log.append(logline(AGENT, f"'{skill}' yetkinliginde MUSAIT teknisyen yok -> atama bekliyor", "warn"))
    return {"work_order": wo, "log": log}


def make_node(ctx: AgentContext):
    async def node(state: FaultState) -> dict:
        if ctx.mode == "react":
            return await _react(ctx, state)
        return await _direct(ctx, state)
    return node
