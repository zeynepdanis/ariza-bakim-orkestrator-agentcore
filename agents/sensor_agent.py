"""Sensor ajani.

Sensor zaman serisini analiz eder, anomali ozetler ve bir GUVEN SKORU uretir.
Guven, titresim spektrumundaki baskin tepe orani (FFT) + sicaklik trendinden
hesaplanir: tek baskin tepe -> NET imza -> yuksek guven; cok tepeli/gurultulu
imza -> dusuk guven (multimodal goruntu adimi tetiklenir).

MCP araci KULLANMAZ (saf sinyal isleme + LLM ozet).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from orchestrator.state import AgentContext, FaultState, logline

AGENT = "sensor"


def _analyze(csv_path: str) -> dict:
    df = pd.read_csv(csv_path)
    vib = df["vibration_mm_s"].to_numpy(dtype=float)
    vib = vib - vib.mean()

    # FFT tepe baskinligi
    spectrum = np.abs(np.fft.rfft(vib * np.hanning(len(vib))))
    spectrum[0] = 0.0
    freqs = np.fft.rfftfreq(len(vib), d=1.0 / 1000.0)
    order = np.argsort(spectrum)[::-1]
    top = spectrum[order[0]]
    rest_mean = spectrum[order[1:]].mean() + 1e-9
    dominance = float(top / rest_mean)
    dominant_freq = float(freqs[order[0]])

    # 0..1 guven: tek baskin tepe -> 1'e yakin
    confidence = float(np.tanh(dominance / 40.0))

    rms = float(np.sqrt(np.mean(vib ** 2)))
    temp = df["temperature_c"].to_numpy(dtype=float)
    temp_max = float(temp.max())
    temp_rise = float(temp[-100:].mean() - temp[:100].mean())

    return {
        "rms_vibration_mm_s": round(rms, 3),
        "dominant_freq_hz": round(dominant_freq, 1),
        "spectral_dominance": round(dominance, 1),
        "temp_max_c": round(temp_max, 1),
        "temp_rise_c": round(temp_rise, 1),
        "confidence": round(confidence, 3),
        "samples": len(df),
    }


def make_node(ctx: AgentContext):
    async def node(state: FaultState) -> dict:
        log: list[str] = [logline(AGENT, f"Sensor akisi analiz ediliyor: {state['sensor_csv']}", "call")]
        feats = _analyze(state["sensor_csv"])
        conf = feats["confidence"]

        # Anomali tipi ipucu (kural tabanli; LLM'e baglam olarak verilir)
        hints = []
        if feats["temp_max_c"] >= 85:
            hints.append("aşırı sıcaklık (>85C)")
        if feats["temp_rise_c"] >= 8:
            hints.append("yükselen sıcaklık trendi")
        if feats["spectral_dominance"] >= 60:
            hints.append("tek baskın titreşim tepesi (dengesizlik imzası)")
        elif feats["spectral_dominance"] < 40:
            hints.append("çok tepeli/gürültülü titreşim (belirsiz imza)")
        hint_text = ", ".join(hints) if hints else "belirgin imza yok"

        summary_text = ctx.llm.chat(
            system=("Sen bir titreşim/sensör analiz uzmanısın. Kısa, teknik Türkçe yaz. "
                    "Türkçe karakterleri (ç, ğ, ı, İ, ö, ş, ü) eksiksiz ve doğru kullan."),
            user=(
                f"Sensör özellikleri: RMS titreşim={feats['rms_vibration_mm_s']} mm/s, "
                f"baskın frekans={feats['dominant_freq_hz']} Hz, "
                f"spektral baskınlık={feats['spectral_dominance']}, "
                f"maks sıcaklık={feats['temp_max_c']}C, sıcaklık artışı={feats['temp_rise_c']}C. "
                f"İpuçları: {hint_text}. 1-2 cümlede anomaliyi özetle."
            ),
            mock=f"Anomali: {hint_text}. Güven {conf:.2f}.",
        )

        feats["anomaly_hint"] = hint_text
        feats["narrative"] = summary_text
        vision_needed = conf < ctx.confidence_threshold

        log.append(logline(AGENT, f"RMS={feats['rms_vibration_mm_s']} mm/s, "
                                  f"baskin={feats['dominant_freq_hz']}Hz, "
                                  f"Tmax={feats['temp_max_c']}C, baskinlik={feats['spectral_dominance']}", "result"))
        log.append(logline(AGENT, f"Anomali: {hint_text}", "info"))
        log.append(logline(AGENT, f"GUVEN SKORU = {conf:.2f}  (esik {ctx.confidence_threshold})", "result"))
        if vision_needed:
            log.append(logline(AGENT, f"Guven DUSUK -> goruntu ajani tetiklenecek (multimodal)", "decision"))
        else:
            log.append(logline(AGENT, f"Guven YUKSEK -> goruntu ajani atlanacak", "decision"))

        return {
            "sensor_summary": feats,
            "confidence": conf,
            "vision_needed": vision_needed,
            "log": log,
        }

    return node
