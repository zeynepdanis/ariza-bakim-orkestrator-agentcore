# Hat-1 Bakım Manueli (Sahte / Demo)

Bu manuel hata kodu -> anlam -> kök neden -> çözüm -> gereken parça eşlemesini içerir.
RAG (docs_mcp_server) bu dosyayı indeksler.

## Hata Kodu: CONV-MOT-IMB-01
- **Birim:** Konveyör tahrik motoru
- **Anlam:** Motor/rotor dengesizliği (imbalance). Devir frekansında (1X) baskın titreşim.
- **Tipik imza:** Tek baskın spektral tepe (rotasyon frekansı). Sıcaklık normal.
- **Kök neden:** Kaplin/rotor hizasızlığı, gevşemiş bağlantı, dengesiz yük dağılımı.
- **Çözüm:** Lazer hizalama ile kaplin hizalama ayarı yapılır; bağlantılar tork değerinde sıkılır.
- **Gereken parça:** YOK (sadece ayar/hizalama).
- **Tahmini süre:** 45 dk. **Öncelik:** orta. **Gereken yetkinlik:** hizalama, konveyör.

## Hata Kodu: ROB-RED-VIB-02
- **Birim:** Robot kolu redüktörü
- **Anlam:** Redüktör titreşimi + yağ kaçağı. Çok harmonikli karışık titreşim imzası.
- **Tipik imza:** Çok sayıda yakın genlikli spektral tepe (dış/yan bant), gürültülü. Sensör güveni DÜŞÜK.
- **Multimodal not:** Sensör belirsiz olduğunda operatör fotoğrafı incelenir; **yağ sızıntısı**
  görülüyorsa keçe arızası teyit edilir.
- **Kök neden:** Yağ keçesi (seal) aşınması -> yağ kaçağı -> yetersiz yağlama -> titreşim.
- **Çözüm:** Redüktör yağ keçesi değişimi ve yağ tamamlama.
- **Gereken parça:** SEAL-RED-204 (1 adet), OIL-ISO-VG220 (1 L).
- **Tahmini süre:** 90 dk. **Öncelik:** yüksek. **Gereken yetkinlik:** redüktör, keçe.

## Hata Kodu: PRESS-BRG-OVH-03
- **Birim:** Pres yatağı (ana rulman)
- **Anlam:** Yatak aşırı ısınması (overheating) + geniş bantlı titreşim.
- **Tipik imza:** Geniş bantlı gürültü + yükselen sıcaklık trendi (>90C). Sensör güveni DÜŞÜK.
- **Multimodal not:** Operatör fotoğrafında **rulman aşınması / çapak** görülüyorsa rulman ömrü bitmiştir.
- **Kök neden:** Rulman aşınması -> artan sürtünme -> ısınma. Yağlama yetmez, parça değişmeli.
- **Çözüm:** Pres yatağı rulman değişimi. Çalışmaya devam edilmemeli (sıcak çalıştırma riski).
- **Gereken parça:** BRG-6209-2RS (1 adet).
- **Tahmini süre:** 180 dk. **Öncelik:** kritik. **Gereken yetkinlik:** rulman, pres.
