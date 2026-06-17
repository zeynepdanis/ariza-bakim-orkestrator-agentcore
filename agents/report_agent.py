"""Raporlama ajani.

Tum pipeline ciktisini ozetleyen bir PDF rapor uretir (reportlab). Sensor bulgusu,
guven skoru, (varsa) goruntu yorumu, kok neden + cozum, stok/tedarik durumu, is emri
ve atanan teknisyen yer alir. Varsa operatör fotografi de gomulur.

MCP araci KULLANMAZ. Cikti: outputs/report_<case>.pdf
"""
from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

import config
from orchestrator.state import AgentContext, FaultState, logline

AGENT = "report"

# Turkce karakterler icin TTF font kaydetmeyi dene
_FONT = "Helvetica"
_FONT_B = "Helvetica-Bold"
for _reg, _bold in [
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]:
    if Path(_reg).exists():
        try:
            pdfmetrics.registerFont(TTFont("TR", _reg))
            pdfmetrics.registerFont(TTFont("TR-B", _bold if Path(_bold).exists() else _reg))
            _FONT, _FONT_B = "TR", "TR-B"
            break
        except Exception:
            pass


def make_node(ctx: AgentContext):
    async def node(state: FaultState) -> dict:
        log: list[str] = []
        rc = state.get("root_cause", {})
        sensor = state.get("sensor_summary", {})
        vision = state.get("vision_result")
        wo = state.get("work_order", {})
        proc = state.get("procurement")
        inv = state.get("inventory_result", [])

        out_path = config.OUTPUT_DIR / f"report_{state['case_id']}.pdf"
        doc = SimpleDocTemplate(str(out_path), pagesize=A4,
                                topMargin=18 * mm, bottomMargin=18 * mm)
        styles = getSampleStyleSheet()
        h1 = ParagraphStyle("h1", parent=styles["Title"], fontName=_FONT_B, fontSize=18)
        h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontName=_FONT_B, fontSize=12,
                            textColor=colors.HexColor("#1f4e79"))
        body = ParagraphStyle("body", parent=styles["BodyText"], fontName=_FONT, fontSize=10, leading=14)

        story = []
        story.append(Paragraph("Arıza &amp; Bakım Raporu", h1))
        story.append(Paragraph(f"Vaka: {state['case_id']} — {state.get('title','')}", body))
        story.append(Spacer(1, 8))

        def section(title, rows):
            story.append(Paragraph(title, h2))
            t = Table([[Paragraph(f"<b>{k}</b>", body), Paragraph(str(v), body)] for k, v in rows],
                      colWidths=[45 * mm, 120 * mm])
            t.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cccccc")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f0f4f8")),
                ("FONTNAME", (0, 0), (-1, -1), _FONT),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]))
            story.append(t)
            story.append(Spacer(1, 8))

        # 1. Sensor
        section("1. Sensör Analizi", [
            ("RMS titreşim", f"{sensor.get('rms_vibration_mm_s')} mm/s"),
            ("Baskın frekans", f"{sensor.get('dominant_freq_hz')} Hz"),
            ("Maks sıcaklık", f"{sensor.get('temp_max_c')} C"),
            ("Anomali", sensor.get("anomaly_hint", "-")),
            ("GÜVEN SKORU", f"{state.get('confidence'):.2f}"),
        ])

        # 2. Goruntu (kosullu)
        if vision:
            section("2. Görüntü Analizi (multimodal — güven düşük olduğu için çalıştı)", [
                ("Bulgu", vision.get("finding", "-")),
            ])
            img_path = vision.get("image_path")
            if img_path and Path(img_path).exists():
                story.append(Image(img_path, width=90 * mm, height=67.5 * mm))
                story.append(Spacer(1, 8))
        else:
            section("2. Görüntü Analizi", [("Durum", "ATLANDI — sensör güveni yüksek")])

        # 3. Kok neden
        section("3. Kök Neden (RAG / docs MCP)", [
            ("Hata kodu", rc.get("fault_code", "-")),
            ("Birim", rc.get("unit", "-")),
            ("Kök neden", rc.get("cause", "-")),
            ("Çözüm", rc.get("solution", "-")),
            ("Açıklama", rc.get("explanation", "-")),
        ])

        # 4. Stok / tedarik (kosullu)
        if inv:
            rows = []
            for i in inv:
                rows.append((i.get("part_code"), f"adet={i.get('qty_on_hand')}, stokta={i.get('in_stock')}, {i.get('location','')}"))
            if proc:
                durum = "ONAYLANDI (PO)" if proc.get("status") == "submitted" else f"{proc.get('status')} (onay bekliyor)"
                rows.append(("Tedarik talebi", f"{durum} — {proc.get('part_code')} x{proc.get('qty')} "
                                               f"(~{proc.get('estimated_lead_time_days')} gün)"))
            section("4. Stok / Tedarik (inventory MCP)", rows)
        else:
            section("4. Stok / Tedarik", [("Durum", "ATLANDI — çözüm parça gerektirmiyor")])

        # 5. Is emri
        section("5. İş Emri (workorder MCP)", [
            ("İş emri no", wo.get("work_order_id", "-")),
            ("Durum", wo.get("status", "-")),
            ("Öncelik", wo.get("priority", "-")),
            ("Atanan teknisyen", (wo.get("assigned_to") or {}).get("name", "atanmadı")),
            ("Tahmini süre", f"{wo.get('estimated_minutes','-')} dk"),
        ])

        story.append(Spacer(1, 6))
        story.append(Paragraph("Not: Mail/Slack ve tedarik talepleri operatör onayına tabidir; "
                               "onaylanmadan gönderilmez/sipariş verilmez.", body))

        doc.build(story)
        log.append(logline(AGENT, f"PDF rapor uretildi: {out_path.name}", "result"))
        return {"report_path": str(out_path), "log": log}

    return node
