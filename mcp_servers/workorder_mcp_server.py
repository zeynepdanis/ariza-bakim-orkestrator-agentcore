"""Work Order MCP Server (lokal, stdio).

Sahte teknisyen JSON'u (data/technicians.json) ile konusur; is emirleri bellekte
tutulur (demo). Arayuz standart MCP — gercek CMMS/SAP PM'e ayni imzayla takilabilir.

Araclar:
  - list_technicians(skill?)                 -> uygun teknisyenler
  - create_work_order(...)                   -> is emri olusturur (id doner)
  - assign_technician(work_order_id, tech_id)-> teknisyen atar
  - get_work_order(work_order_id)            -> is emri detayi

Aksiyon ajani bu server'a baglanir.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.fastmcp import FastMCP  # noqa: E402

import config  # noqa: E402

mcp = FastMCP("workorder")

# Is emirleri diske kaydedilir. (MCP client her cagride yeni stdio oturumu actigi icin
# bellek-ici durum cagrilar arasinda kaybolur; kalici demo durumu icin dosya kullaniyoruz.)
_STORE = config.OUTPUT_DIR / "work_orders.json"


def _load_store() -> dict:
    if _STORE.exists():
        return json.loads(_STORE.read_text(encoding="utf-8"))
    return {"counter": 1000, "orders": {}}


def _save_store(store: dict) -> None:
    _STORE.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_techs() -> list[dict]:
    return json.loads(config.TECHNICIANS_JSON.read_text(encoding="utf-8")).get("technicians", [])


@mcp.tool()
def list_technicians(skill: str = "") -> dict:
    """Teknisyenleri listeler. skill verilirse o yetkinlige ve musaitlige gore filtreler."""
    techs = _load_techs()
    if skill:
        s = skill.lower()
        techs = [t for t in techs if any(s in sk.lower() for sk in t["skills"]) ]
    return {"count": len(techs), "technicians": techs}


@mcp.tool()
def create_work_order(unit: str, fault_code: str, description: str,
                      priority: str = "orta", required_skill: str = "",
                      parts: list[str] | None = None,
                      estimated_minutes: int = 60) -> dict:
    """Yeni is emri olusturur ve work_order_id doner. Henuz teknisyen atanmamistir."""
    store = _load_store()
    wid = f"WO-{store['counter']}"
    store["counter"] += 1
    # parts savunmaci normalizasyon: liste/dict/string her ne gelirse string listesine cevir
    if isinstance(parts, dict):
        parts_list = list(parts.keys())
    elif isinstance(parts, str):
        parts_list = [parts]
    else:
        parts_list = list(parts) if parts else []
    wo = {
        "work_order_id": wid,
        "unit": unit,
        "fault_code": fault_code,
        "description": description,
        "priority": priority,
        "required_skill": required_skill,
        "parts": parts_list,
        "estimated_minutes": estimated_minutes,
        "status": "open",
        "assigned_to": None,
    }
    store["orders"][wid] = wo
    _save_store(store)
    return wo


@mcp.tool()
def assign_technician(work_order_id: str, tech_id: str) -> dict:
    """Bir is emrine teknisyen atar."""
    store = _load_store()
    wo = store["orders"].get(work_order_id)
    if not wo:
        return {"ok": False, "message": f"Is emri bulunamadi: {work_order_id}"}
    tech = next((t for t in _load_techs() if t["id"] == tech_id), None)
    if not tech:
        return {"ok": False, "message": f"Teknisyen bulunamadi: {tech_id}"}
    wo["assigned_to"] = {"id": tech["id"], "name": tech["name"]}
    wo["status"] = "assigned"
    _save_store(store)
    return {"ok": True, "work_order": wo}


@mcp.tool()
def get_work_order(work_order_id: str) -> dict:
    """Is emri detayini doner."""
    wo = _load_store()["orders"].get(work_order_id)
    return wo or {"ok": False, "message": f"Is emri bulunamadi: {work_order_id}"}


if __name__ == "__main__":
    mcp.run(transport="stdio")
