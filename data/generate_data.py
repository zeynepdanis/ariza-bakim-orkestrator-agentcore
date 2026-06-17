"""Demo veri setini üretir (sensör zaman serileri, görüntüler, manueller, JSON'lar).

Çalıştırma:
    python data/generate_data.py

3 tutarlı demo vakası üretir:
  VAKA A: Konveyör motoru dengesizlik  -> sensör NET (güven YÜKSEK) -> görüntü atlanır,
          çözüm hizalama ayarı -> parça YOK -> stok atlanır.
  VAKA B: Robot kolu redüktörü titreşim -> sensör KARIŞIK (güven DÜŞÜK) -> görüntü: yağ
          sızıntısı -> keçe değişimi -> parça STOKTA VAR -> depodan al.
  VAKA C: Pres yatağı ısınma -> sensör KARIŞIK (güven DÜŞÜK) -> görüntü: rulman aşınması
          -> rulman değişimi -> stokta 0 -> tedarik talebi onaya.

Sensör imzası NET olduğunda spektral tepe baskındır (yüksek güven), KARIŞIK olduğunda
çok sayıda tepe + gürültü vardır (düşük güven). Güven skoru sensör ajanında FFT tepe
baskınlığından hesaplanır; burada sadece o sonucu verecek sinyali üretiyoruz.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import (  # noqa: E402
    IMAGE_DIR,
    INVENTORY_JSON,
    MANUAL_DIR,
    SENSOR_DIR,
    TECHNICIANS_JSON,
)

RNG = np.random.default_rng(42)
FS = 1000          # örnekleme frekansı (Hz)
DURATION = 2.0     # saniye
N = int(FS * DURATION)
T = np.arange(N) / FS


def _clean_signature(base_freq: float, amp: float, noise: float) -> np.ndarray:
    """Tek baskın frekanslı NET imza -> yüksek güven üretir."""
    sig = amp * np.sin(2 * np.pi * base_freq * T)
    sig += 0.15 * amp * np.sin(2 * np.pi * 2 * base_freq * T)  # küçük 2. harmonik
    sig += noise * RNG.standard_normal(N)
    return sig


def _messy_signature(freqs, amps, noise: float) -> np.ndarray:
    """Birçok yakın genlikli frekans + yüksek gürültü -> düşük güven üretir."""
    sig = np.zeros(N)
    for f, a in zip(freqs, amps):
        phase = RNG.uniform(0, 2 * np.pi)
        sig += a * np.sin(2 * np.pi * f * T + phase)
    sig += noise * RNG.standard_normal(N)
    return sig


def _write_csv(case: str, df: pd.DataFrame) -> None:
    path = SENSOR_DIR / f"case_{case}.csv"
    df.to_csv(path, index=False)
    print(f"  [sensor] {path.relative_to(ROOT)}  ({len(df)} satir)")


def generate_sensors() -> None:
    print("Sensor zaman serileri uretiliyor...")

    # ---- VAKA A: Konveyör motoru dengesizlik — NET imza (yüksek güven) ----
    # Dengesizlik = devir frekansında (1X) tek baskın tepe. Temiz sinyal.
    rpm = 1500.0
    rot_hz = rpm / 60.0  # 25 Hz
    vib = _clean_signature(rot_hz, amp=4.0, noise=0.2)
    df_a = pd.DataFrame({
        "time_s": T,
        "vibration_mm_s": vib,                              # baskın 25 Hz tepe
        "temperature_c": 52 + 0.5 * RNG.standard_normal(N), # normal sıcaklık
        "current_a": 12 + 0.1 * RNG.standard_normal(N),
        "rpm": rpm + 2 * RNG.standard_normal(N),
    })
    _write_csv("A", df_a)

    # ---- VAKA B: Robot kolu redüktörü titreşim — KARIŞIK (düşük güven) ----
    # Birden çok dişli/redüktör harmoniği + yan bantlar; tek baskın tepe yok.
    vib = _messy_signature(
        freqs=[18, 37, 53, 71, 96, 142],
        amps=[2.1, 1.9, 2.3, 1.8, 2.0, 1.7],
        noise=1.4,
    )
    df_b = pd.DataFrame({
        "time_s": T,
        "vibration_mm_s": vib,
        "temperature_c": 61 + 1.5 * RNG.standard_normal(N),  # hafif yüksek
        "current_a": 18 + 0.6 * RNG.standard_normal(N),
        "rpm": 900 + 8 * RNG.standard_normal(N),
    })
    _write_csv("B", df_b)

    # ---- VAKA C: Pres yatağı ısınma — KARIŞIK + sıcaklık trendi (düşük güven) ----
    # Rulman aşınması geniş bantlı gürültü + yükselen sıcaklık trendi.
    vib = _messy_signature(
        freqs=[24, 49, 88, 121, 157, 203, 256],
        amps=[1.6, 1.8, 1.7, 1.9, 1.5, 1.6, 1.4],
        noise=1.8,
    )
    temp_trend = np.linspace(70, 96, N)  # ısınma trendi
    df_c = pd.DataFrame({
        "time_s": T,
        "vibration_mm_s": vib,
        "temperature_c": temp_trend + 1.2 * RNG.standard_normal(N),  # AŞIRI ISINMA
        "current_a": 24 + 1.0 * RNG.standard_normal(N),
        "rpm": 300 + 5 * RNG.standard_normal(N),
    })
    _write_csv("C", df_c)


def _make_image(filename: str, title: str, label: str, color: tuple) -> None:
    """Operatör fotoğrafı yerine, üzerinde arıza etiketi yazan görsel üretir.

    Gerçek foto olmadığından vision modeli okuyabilsin diye büyük metin yazıyoruz.
    Arayüz gerçekte gerçek fotoğrafla da çalışır.
    """
    from PIL import Image, ImageDraw, ImageFont

    W, H = 800, 600
    img = Image.new("RGB", (W, H), (38, 38, 42))
    d = ImageDraw.Draw(img)

    def font(size):
        for name in ("DejaVuSans-Bold.ttf", "Arial Bold.ttf", "Arial.ttf"):
            try:
                return ImageFont.truetype(name, size)
            except OSError:
                continue
        return ImageFont.load_default()

    # makine gövdesi
    d.rectangle([60, 120, 740, 480], fill=(70, 72, 78), outline=(120, 120, 130), width=3)
    # arıza bölgesi (renkli leke / aşınma)
    d.ellipse([300, 250, 520, 400], fill=color, outline=(20, 20, 20), width=2)

    d.text((W // 2, 40), title, fill=(230, 230, 235), font=font(30), anchor="mm")
    d.text((W // 2, 520), label, fill=(255, 215, 0), font=font(40), anchor="mm")
    d.text((W // 2, 565), "[OPERATOR FOTOGRAFI - SIMULE]", fill=(150, 150, 155),
           font=font(18), anchor="mm")

    path = IMAGE_DIR / filename
    img.save(path)
    print(f"  [image]  {path.relative_to(ROOT)}")


def generate_images() -> None:
    print("Goruntuler uretiliyor...")
    # VAKA B: yağ sızıntısı (koyu kahve/siyah leke)
    _make_image("case_B_robot_reducer.png",
                "Robot Kolu Reduktoru - Yakin Cekim",
                "YAG SIZINTISI", color=(45, 30, 15))
    # VAKA C: rulman aşınması (metalik aşınma / çapak)
    _make_image("case_C_press_bearing.png",
                "Pres Yatagi Rulmani - Yakin Cekim",
                "RULMAN ASINMASI", color=(110, 95, 80))
    # VAKA A için görsel ÜRETMİYORUZ (sensör net, görüntü atlanacak).


def generate_inventory() -> None:
    print("inventory.json uretiliyor...")
    inventory = {
        "warehouse": "Hat-1 Merkez Depo",
        "parts": [
            # VAKA B parçası: STOKTA VAR
            {
                "part_code": "SEAL-RED-204",
                "name": "Reduktor kecesi (yag keçesi) 204",
                "qty_on_hand": 5,
                "min_stock": 2,
                "location": "Raf D3-12",
                "unit_price_try": 480.0,
                "lead_time_days": 3,
            },
            # VAKA C parçası: STOKTA YOK (0)
            {
                "part_code": "BRG-6209-2RS",
                "name": "Rulman 6209-2RS (pres yatagi)",
                "qty_on_hand": 0,
                "min_stock": 1,
                "location": "Raf A1-04",
                "unit_price_try": 1250.0,
                "lead_time_days": 7,
            },
            # Dolgu / gerçekçilik için ek parçalar
            {
                "part_code": "OIL-ISO-VG220",
                "name": "Reduktor yagi ISO VG220 (1L)",
                "qty_on_hand": 18,
                "min_stock": 4,
                "location": "Raf D3-15",
                "unit_price_try": 220.0,
                "lead_time_days": 2,
            },
            {
                "part_code": "BELT-CONV-A45",
                "name": "Konveyor kayisi A45",
                "qty_on_hand": 7,
                "min_stock": 2,
                "location": "Raf B2-09",
                "unit_price_try": 640.0,
                "lead_time_days": 5,
            },
        ],
    }
    INVENTORY_JSON.write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  [json]   {INVENTORY_JSON.relative_to(ROOT)}")


def generate_technicians() -> None:
    print("technicians.json uretiliyor...")
    technicians = {
        "technicians": [
            {"id": "T-01", "name": "Ahmet Yilmaz", "skills": ["mekanik", "hizalama", "konveyor"],
             "shift": "gunduz", "available": True},
            {"id": "T-02", "name": "Elif Demir", "skills": ["redüktor", "keçe", "yaglama", "robotik"],
             "shift": "gunduz", "available": True},
            {"id": "T-03", "name": "Mehmet Kaya", "skills": ["rulman", "pres", "hidrolik"],
             "shift": "gunduz", "available": True},
            {"id": "T-04", "name": "Zeynep Arslan", "skills": ["elektrik", "sensor", "PLC"],
             "shift": "gece", "available": False},
        ]
    }
    TECHNICIANS_JSON.write_text(json.dumps(technicians, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  [json]   {TECHNICIANS_JSON.relative_to(ROOT)}")


def generate_manuals() -> None:
    print("Manueller ve gecmis kayitlar uretiliyor...")

    manual = """# Hat-1 Bakim Manueli (Sahte / Demo)

Bu manuel hata kodu -> anlam -> kok neden -> cozum -> gereken parca eslemesini icerir.
RAG (docs_mcp_server) bu dosyayi indeksler.

## Hata Kodu: CONV-MOT-IMB-01
- **Birim:** Konveyor tahrik motoru
- **Anlam:** Motor/rotor dengesizligi (imbalance). Devir frekansinda (1X) baskin titresim.
- **Tipik imza:** Tek baskin spektral tepe (rotasyon frekansi). Sicaklik normal.
- **Kok neden:** Kaplin/rotor hizasizligi, gevsemis baglanti, dengesiz yuk dagilimi.
- **Cozum:** Lazer hizalama ile kaplin hizalama ayari yapilir; baglantilar tork degerinde sikilir.
- **Gereken parca:** YOK (sadece ayar/hizalama).
- **Tahmini sure:** 45 dk. **Oncelik:** orta. **Gereken yetkinlik:** hizalama, konveyor.

## Hata Kodu: ROB-RED-VIB-02
- **Birim:** Robot kolu reduktoru
- **Anlam:** Reduktor titresimi + yag kacagi. Cok harmonikli karisik titresim imzasi.
- **Tipik imza:** Cok sayida yakin genlikli spektral tepe (dis/yan bant), gurultulu. Sensor guveni DUSUK.
- **Multimodal not:** Sensor belirsiz oldugunda operator fotografi incelenir; **yag sizintisi**
  goruluyorsa keçe arizasi teyit edilir.
- **Kok neden:** Yag kecesi (seal) asinmasi -> yag kacagi -> yetersiz yaglama -> titresim.
- **Cozum:** Reduktor yag kecesi degisimi ve yag tamamlama.
- **Gereken parca:** SEAL-RED-204 (1 adet), OIL-ISO-VG220 (1 L).
- **Tahmini sure:** 90 dk. **Oncelik:** yuksek. **Gereken yetkinlik:** redüktor, keçe.

## Hata Kodu: PRESS-BRG-OVH-03
- **Birim:** Pres yatagi (ana rulman)
- **Anlam:** Yatak asiri isinmasi (overheating) + genis bantli titresim.
- **Tipik imza:** Genis bantli gurultu + yukselen sicaklik trendi (>90C). Sensor guveni DUSUK.
- **Multimodal not:** Operator fotografinda **rulman asinmasi / capak** goruluyorsa rulman omru bitmistir.
- **Kok neden:** Rulman asinmasi -> artan surtunme -> isinma. Yaglama yetmez, parca degismeli.
- **Cozum:** Pres yatagi rulman degisimi. Calismaya devam edilmemeli (sicak calistirma riski).
- **Gereken parca:** BRG-6209-2RS (1 adet).
- **Tahmini sure:** 180 dk. **Oncelik:** kritik. **Gereken yetkinlik:** rulman, pres.
"""
    (MANUAL_DIR / "maintenance_manual.md").write_text(manual, encoding="utf-8")
    print(f"  [manual] {(MANUAL_DIR / 'maintenance_manual.md').relative_to(ROOT)}")

    history = """# Gecmis Ariza Kayitlari (Sahte / Demo)

## Kayit #2024-118
- Birim: Konveyor tahrik motoru. Hata kodu: CONV-MOT-IMB-01.
- Belirti: 1X devir frekansinda yuksek titresim, sicaklik normal.
- Yapilan: Kaplin lazer hizalamasi, baglanti torklama. Parca degisimi olmadi.
- Sonuc: Titresim 4.0 -> 0.8 mm/s'ye dustu. Kapandi. Sure 40 dk.

## Kayit #2024-203
- Birim: Robot kolu reduktoru. Hata kodu: ROB-RED-VIB-02.
- Belirti: Karisik titresim, sensor net degildi. Fotografta yag sizintisi tespit edildi.
- Yapilan: Yag kecesi (SEAL-RED-204) degisimi + yag tamamlama (OIL-ISO-VG220). Parca depoda vardi.
- Sonuc: Kacak durdu, titresim normallesti. Sure 85 dk.

## Kayit #2024-251
- Birim: Pres yatagi. Hata kodu: PRESS-BRG-OVH-03.
- Belirti: Yatak isinmasi 94C, genis bantli titresim. Fotografta rulman capagi/asinma goruldu.
- Yapilan: Rulman (BRG-6209-2RS) stokta yoktu, acil tedarik talebi acildi, onay sonrasi degisildi.
- Sonuc: Sicaklik normale dondu. Tedarik nedeniyle bekleme oldu. Sure 180 dk + tedarik.
"""
    (MANUAL_DIR / "fault_history.md").write_text(history, encoding="utf-8")
    print(f"  [manual] {(MANUAL_DIR / 'fault_history.md').relative_to(ROOT)}")


def main() -> None:
    print("=" * 64)
    print("DEMO VERI SETI URETIMI")
    print("=" * 64)
    generate_sensors()
    generate_images()
    generate_inventory()
    generate_technicians()
    generate_manuals()
    print("=" * 64)
    print("TAMAMLANDI. Veriler data/ altinda.")
    print("=" * 64)


if __name__ == "__main__":
    main()
