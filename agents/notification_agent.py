"""Bildirim ajani.

Bakim ekibine e-posta ve Slack TASLAGI hazirlar. Side-effect kurali: hicbir sey
otomatik GONDERILMEZ — notification MCP server her zaman 'draft_only' doner. LLM
taslak metnini yazar; gercek gonderim insan onayina birakilir.

Bagli MCP server: notification  (draft_email, draft_slack)
"""
from __future__ import annotations

from orchestrator.state import AgentContext, FaultState, logline

AGENT = "notification"


def make_node(ctx: AgentContext):
    async def node(state: FaultState) -> dict:
        log: list[str] = []
        rc = state.get("root_cause", {})
        wo = state.get("work_order", {})
        proc = state.get("procurement")
        tech = (wo.get("assigned_to") or {}).get("name", "atanmadi")

        proc_note = ""
        if proc:
            proc_note = (f"\nDİKKAT: {proc.get('part_code')} stokta yok; "
                         f"tedarik talebi (TASLAK) onayınızı bekliyor.")

        body = ctx.llm.chat(
            system=("Sen bir bakım koordinatörüsün. Kısa, profesyonel bir Türkçe bildirim yaz. "
                    "Türkçe karakterleri (ç, ğ, ı, İ, ö, ş, ü) eksiksiz ve doğru kullan."),
            user=(
                f"Şu bilgilerle bakım ekibine kısa bir bildirim yaz:\n"
                f"Birim: {rc.get('unit')}, Hata: {rc.get('fault_code')}, "
                f"Çözüm: {rc.get('solution')}, Öncelik: {rc.get('priority')}, "
                f"İş emri: {wo.get('work_order_id')}, Teknisyen: {tech}.{proc_note}"
            ),
            mock=(f"[Bakım Bildirimi] {rc.get('unit')} - {rc.get('fault_code')}. "
                  f"Çözüm: {rc.get('solution')}. İş emri {wo.get('work_order_id')}, "
                  f"teknisyen {tech}, öncelik {rc.get('priority')}.{proc_note}"),
        )

        subject = f"[{rc.get('priority','-').upper()}] {rc.get('unit','')} — {wo.get('work_order_id','')}"
        email = await ctx.hub.call("notification", "draft_email",
                                   to="bakim-ekibi@fabrika.local", subject=subject, body=body)
        log.append(logline(AGENT, f"notification.draft_email -> status={email.get('status')} (gonderilmedi)", "mcp"))
        slack = await ctx.hub.call("notification", "draft_slack",
                                   channel="#hat-1-bakim", body=body)
        log.append(logline(AGENT, f"notification.draft_slack -> status={slack.get('status')} (gonderilmedi)", "mcp"))
        log.append(logline(AGENT, "Mail + Slack TASLAK hazir (onizleme; otomatik gonderim YOK)", "decision"))

        return {"notifications": {"email": email, "slack": slack}, "log": log}

    return node
