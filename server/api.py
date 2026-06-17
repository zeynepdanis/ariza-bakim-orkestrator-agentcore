"""FastAPI backend — Multimodal Ariza & Bakim Orkestratoru.

React SPA'in konustugu HTTP katmani. Orkestratorun kendisi degismez; bu sunucu:
  - vakayi uctan uca calistirir (POST /api/run) ve sonucu kalici saklar,
  - operator ONAYIYLA gercek aksiyonlari tetikler:
       * tedarik talebini PO'ya yukseltir  (POST /api/runs/{id}/procurement/approve)
       * bildirim e-postasini GERCEKTEN gonderir (POST /api/runs/{id}/notifications/send)
  - PDF raporu ve vision gorselini servis eder.

Insan-onayli tasarim: otomatik akis yalnizca TASLAK uretir; gercek side-effect'ler
(satin-alma, mail) yalnizca bu endpoint'ler uzerinden, operator onayiyla olur.

Calistirma:
    uvicorn server.api:app --reload --port 8000
    # veya:  python server/api.py
"""
from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI, File, HTTPException, UploadFile  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

import config  # noqa: E402
from llm_client import client as llm  # noqa: E402
from mcp_client import MCPToolHub  # noqa: E402
from pipeline import CASES, run_single, sensor_gate  # noqa: E402

UPLOAD_DIR = config.OUTPUT_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Ariza & Bakim Orkestratoru API", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],          # demo; uretimde frontend origin'i ile sinirlandirin
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------- yardimcilar
def _jsonable(obj: Any) -> Any:
    """numpy/Path gibi tipleri JSON'a uygun hale getirir (recursive)."""
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    # numpy skalerleri .item() destekler; digerleri str'e duser
    for attr in ("item",):
        if hasattr(obj, attr):
            try:
                return obj.item()
            except Exception:  # noqa: BLE001
                break
    return str(obj)


def _run_path(run_id: str) -> Path:
    return config.RUNS_DIR / f"{run_id}.json"


def _load_run(run_id: str) -> dict:
    p = _run_path(run_id)
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"Calisma bulunamadi: {run_id}")
    return json.loads(p.read_text(encoding="utf-8"))


def _save_run(record: dict) -> None:
    _run_path(record["run_id"]).write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# --------------------------------------------------------------------------- modeller
class RunRequest(BaseModel):
    case: str
    mode: str | None = None


class ApproveRequest(BaseModel):
    approver: str = "operator"


# --------------------------------------------------------------------------- meta
@app.get("/api/health")
async def health() -> dict:
    out = {
        "bedrock": llm.health(),
        "region": config.BEDROCK_REGION,
        "chat_model": config.BEDROCK_CHAT_MODEL_ID,
        "vision_model": config.BEDROCK_VISION_MODEL_ID,
        "embed_model": config.BEDROCK_EMBED_MODEL_ID,
        "confidence_threshold": config.CONFIDENCE_THRESHOLD,
        "agent_mode": config.AGENT_MODE,
        "smtp_configured": bool(config.SMTP_HOST),
        "mcp_backend": config.MCP_BACKEND,
    }
    # Hangi MCP araci BULUTTAN (AgentCore) hangisi LOKAL'den geliyor?
    try:
        async with MCPToolHub() as hub:
            out["mcp_cloud_servers"] = hub.cloud_servers()
            out["mcp_routing"] = hub.routing()
            if hub.cloud_errors:
                out["mcp_cloud_errors"] = hub.cloud_errors
    except Exception as exc:  # health endpoint'i asla kirilmasin
        out["mcp_error"] = f"{type(exc).__name__}: {exc}"
    return out


@app.get("/api/cases")
async def cases() -> dict:
    return {
        "cases": [
            {"key": k, "title": v["title"], "asset": v["asset"],
             "has_image": bool(v.get("image_path"))}
            for k, v in CASES.items()
        ],
        "modes": ["react", "direct"],
    }


# --------------------------------------------------------------------------- calistir
def _complete_record(run_id: str, case: str, mode: str, state: dict) -> dict:
    """Tamamlanmis bir kosu kaydi olusturur (full state + onay durumlari)."""
    return {
        "run_id": run_id,
        "case": case,
        "mode": mode,
        "status": "complete",
        "state": _jsonable(state),
        "procurement_status": "draft" if state.get("procurement") else "none",
        "email_status": "draft",
    }


@app.post("/api/run")
async def run(req: RunRequest) -> dict:
    if req.case not in CASES:
        raise HTTPException(status_code=400, detail=f"Geçersiz vaka: {req.case}")
    mode = (req.mode or config.AGENT_MODE).lower()
    run_id = uuid.uuid4().hex[:12]

    # 1. Faz: sadece sensor analizi — goruntu gerekli mi?
    gate = sensor_gate(req.case)

    if gate["vision_needed"]:
        # Sensor belirsiz -> KULLANICIYA fotograf yukleme cagrisi yap, akisi DURDUR.
        record = {
            "run_id": run_id,
            "case": req.case,
            "mode": mode,
            "status": "awaiting_image",
            "confidence": gate["confidence"],
            "threshold": gate["threshold"],
            "sensor": _jsonable(gate["sensor"]),
            "message": (f"Sensör güveni düşük ({gate['confidence']:.2f} < {gate['threshold']}). "
                        f"Otomatik teşhis yetersiz — lütfen arızalı ekipmanın fotoğrafını yükleyin; "
                        f"multimodal görüntü analiziyle teşhise devam edilecek."),
        }
        _save_run(record)
        return record

    # Güven yüksek -> görüntü gerekmez, akış uçtan uca çalışır (görselsiz).
    state = await run_single(req.case, mode=mode, image_path=None)
    record = _complete_record(run_id, req.case, mode, state)
    _save_run(record)
    return record


@app.post("/api/runs/{run_id}/upload-image")
async def upload_image(run_id: str, file: UploadFile = File(...)) -> dict:
    """Kullanicinin yukledigi fotografi alir ve akisi (vision -> ... -> bildirim) tamamlar."""
    record = _load_run(run_id)
    if record.get("status") != "awaiting_image":
        raise HTTPException(status_code=409, detail="Bu çalışma fotoğraf beklemiyor.")

    suffix = Path(file.filename or "upload.png").suffix or ".png"
    if suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        raise HTTPException(status_code=400, detail="Desteklenmeyen görsel biçimi.")
    dest = UPLOAD_DIR / f"{run_id}{suffix}"
    dest.write_bytes(await file.read())

    # 2. Faz: yuklenen gorselle uctan uca calistir.
    state = await run_single(record["case"], mode=record["mode"], image_path=str(dest))
    record = _complete_record(run_id, record["case"], record["mode"], state)
    record["uploaded_image"] = str(dest)
    _save_run(record)
    return record


@app.get("/api/runs/{run_id}")
async def get_run(run_id: str) -> dict:
    return _load_run(run_id)


# --------------------------------------------------------------------------- ONAY: tedarik
@app.post("/api/runs/{run_id}/procurement/approve")
async def approve_procurement(run_id: str, req: ApproveRequest) -> dict:
    record = _load_run(run_id)
    proc = record["state"].get("procurement")
    if not proc:
        raise HTTPException(status_code=400, detail="Bu calismada tedarik talebi yok.")
    if record.get("procurement_status") == "submitted":
        raise HTTPException(status_code=409, detail="Tedarik zaten onaylandi.")

    async with MCPToolHub() as hub:
        po = await hub.call(
            "inventory", "submit_procurement_request",
            part_code=proc.get("part_code"), qty=proc.get("qty"),
            reason=proc.get("reason", ""), approver=req.approver,
        )

    record["state"]["procurement"] = {**proc, **po}
    record["procurement_status"] = "submitted"
    record["state"].setdefault("log", []).append(
        f"  ✓ [ONAY] Tedarik {req.approver} tarafindan onaylandi -> {po.get('po_id')}"
    )
    _save_run(record)
    return {"run_id": run_id, "procurement": record["state"]["procurement"],
            "procurement_status": "submitted"}


# --------------------------------------------------------------------------- ONAY: e-posta
@app.post("/api/runs/{run_id}/notifications/send")
async def send_notification(run_id: str, req: ApproveRequest) -> dict:
    record = _load_run(run_id)
    notif = record["state"].get("notifications", {})
    email = notif.get("email")
    if not email:
        raise HTTPException(status_code=400, detail="Bu calismada e-posta taslagi yok.")
    if record.get("email_status") == "sent":
        raise HTTPException(status_code=409, detail="E-posta zaten gonderildi.")

    async with MCPToolHub() as hub:
        result = await hub.call(
            "notification", "send_email",
            to=email.get("to"), subject=email.get("subject"),
            body=email.get("body"), approver=req.approver,
        )

    record["state"]["notifications"]["email"] = {**email, **result}
    record["email_status"] = result.get("status", "error")
    record["state"].setdefault("log", []).append(
        f"  🔌 MCP [ONAY] notification.send_email -> status={result.get('status')}"
    )
    _save_run(record)

    if result.get("status") not in ("sent", "not_configured"):
        # gonderim hata verdi ama UI'in gormesi icin 200 yerine 502
        raise HTTPException(status_code=502, detail=result)
    return {"run_id": run_id, "email": record["state"]["notifications"]["email"],
            "email_status": record["email_status"]}


# --------------------------------------------------------------------------- dosyalar
@app.get("/api/runs/{run_id}/report")
async def report(run_id: str):
    record = _load_run(run_id)
    rp = record["state"].get("report_path")
    if not rp or not Path(rp).exists():
        raise HTTPException(status_code=404, detail="PDF rapor bulunamadi.")
    return FileResponse(rp, media_type="application/pdf", filename=Path(rp).name)


@app.get("/api/runs/{run_id}/image")
async def image(run_id: str):
    record = _load_run(run_id)
    vision = record["state"].get("vision_result") or {}
    img = vision.get("image_path")
    if not img or not Path(img).exists():
        raise HTTPException(status_code=404, detail="Gorsel yok.")
    return FileResponse(img)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server.api:app", host="0.0.0.0", port=8000, reload=False)
