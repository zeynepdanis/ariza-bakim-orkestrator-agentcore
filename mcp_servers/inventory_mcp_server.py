"""Inventory MCP Server (lokal, stdio).

Sahte stok JSON'u (data/inventory.json) ile konusur ama arayuz standart MCP'dir;
ileride gercek ERP/WMS'e ayni imzayla baglanabilir.

Araclar:
  - check_inventory(part_code)                  -> parca stok durumu
  - create_procurement_request(part_code, qty)  -> tedarik talebi (TASLAK kayit)
  - list_low_stock()                            -> min_stock altindaki parcalar

Stok ajani bu server'a baglanir.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# proje kokunu path'e ekle (subprocess olarak calistirildiginda)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.fastmcp import FastMCP  # noqa: E402

import config  # noqa: E402

mcp = FastMCP("inventory")


def _load() -> dict:
    return json.loads(config.INVENTORY_JSON.read_text(encoding="utf-8"))


@mcp.tool()
def check_inventory(part_code: str) -> dict:
    """Verilen parca kodunun stok durumunu doner.

    Donen alanlar: found, part_code, name, qty_on_hand, in_stock, location,
    lead_time_days, unit_price_try.
    """
    data = _load()
    for p in data.get("parts", []):
        if p["part_code"].upper() == part_code.upper():
            return {
                "found": True,
                "part_code": p["part_code"],
                "name": p["name"],
                "qty_on_hand": p["qty_on_hand"],
                "in_stock": p["qty_on_hand"] > 0,
                "location": p["location"],
                "lead_time_days": p["lead_time_days"],
                "unit_price_try": p["unit_price_try"],
            }
    return {"found": False, "part_code": part_code, "in_stock": False,
            "qty_on_hand": 0, "message": "Parca katalogda bulunamadi"}


@mcp.tool()
def create_procurement_request(part_code: str, qty: int, reason: str = "") -> dict:
    """Tedarik talebi TASLAGI olusturur (gercek siparis VERMEZ; onay bekler).

    Donen: status='draft', talep detaylari ve tahmini teslim suresi.
    """
    data = _load()
    match = next((p for p in data.get("parts", []) if p["part_code"].upper() == part_code.upper()), None)
    lead = match["lead_time_days"] if match else None
    price = match["unit_price_try"] if match else None
    return {
        "status": "draft",                 # ASLA otomatik onaylanmaz
        "requires_approval": True,
        "part_code": part_code,
        "qty": qty,
        "reason": reason,
        "estimated_lead_time_days": lead,
        "estimated_total_try": (price * qty) if price else None,
        "note": "Bu bir TASLAK tedarik talebidir. Insan onayi olmadan siparis verilmez.",
    }


@mcp.tool()
def submit_procurement_request(part_code: str, qty: int, reason: str = "",
                               approver: str = "operator") -> dict:
    """Tedarik talebini ONAYLAR ve resmi PO kaydina yukseltir (insan onayindan sonra).

    create_procurement_request bir TASLAK uretir; bu arac operator onayindan sonra
    cagrilir ve talebi status='submitted' bir satin-alma siparisine (PO) cevirip
    data/procurement_requests.json'a kalici yazar. Uretimde bu adim gercek ERP/satin-
    alma sistemine ayni imzayla baglanir. Otomatik degildir — yalnizca onayla cagrilir.
    """
    data = _load()
    match = next((p for p in data.get("parts", []) if p["part_code"].upper() == part_code.upper()), None)
    lead = match["lead_time_days"] if match else None
    price = match["unit_price_try"] if match else None

    store = config.PROCUREMENT_JSON
    existing = []
    if store.exists():
        try:
            existing = json.loads(store.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            existing = []
    po_id = f"PO-{len(existing) + 1:04d}"
    record = {
        "po_id": po_id,
        "status": "submitted",            # onaylandi -> resmi PO
        "requires_approval": False,
        "approved_by": approver,
        "part_code": part_code,
        "qty": qty,
        "reason": reason,
        "estimated_lead_time_days": lead,
        "estimated_total_try": (price * qty) if price else None,
        "note": f"Tedarik talebi {approver} tarafindan ONAYLANDI; PO {po_id} olusturuldu.",
    }
    existing.append(record)
    store.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


@mcp.tool()
def list_low_stock() -> dict:
    """min_stock seviyesinin altindaki parcalari listeler."""
    data = _load()
    low = [p for p in data.get("parts", []) if p["qty_on_hand"] < p["min_stock"]]
    return {"count": len(low), "parts": low}


if __name__ == "__main__":
    mcp.run(transport="stdio")
