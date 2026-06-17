# Multimodal Arıza & Bakım Orkestratörü (MCP'li)

Otomotiv üretim hattı için **agentic** bir arıza & bakım sistemi. Bir orkestratör
ajan, alt uzman ajanları **duruma göre** (koşullu) çağırır. Tüm model çağrıları (metin,
vision, embedding) **AWS Bedrock** üzerinden yapılır (lokal Ollama'nın yerini aldı);
ajanların dış-sistem araçları **MCP (Model Context Protocol)** server'ları arkasındadır.
Hackathon demosu: gerçek fabrika entegrasyonu yok, MCP server'lar sahte JSON ile konuşur
ama arayüz standart MCP — ileride gerçek ERP/CMMS'e değişmeden takılır.

> **AWS Bedrock gerekir.** Model çağrıları için AWS kimlik bilgileri ve ağ erişimi
> gerekir (bkz. [Kurulum](#4-kurulum)). Kimlik bilgisi olmadan **çevrimdışı** test için
> `MOCK_LLM=1` ile deterministik mock modunu kullanın. MCP server'lar ise hâlâ lokaldir.

---

## 1. Mimari (koşullu orkestra)

```
                          ┌─────────────┐
                START ───▶│  Sensör     │  anomali + GÜVEN SKORU (FFT + sıcaklık)
                          └──────┬──────┘
                 güven<eşik │            │ güven≥eşik
                            ▼            │
                     ┌───────────┐       │   (GÖRÜNTÜ ATLANIR)
                     │  Görüntü  │◀──────┘
                     │ (vision)  │  operatör fotoğrafını lokal vision modelle okur
                     └─────┬─────┘
                           ▼
                     ┌───────────┐
                     │ Kök Neden │  RAG (docs MCP) → hata kodu, çözüm, parça
                     └─────┬─────┘
              parça var │        │ parça yok
                        ▼        │   (STOK ATLANIR)
                  ┌──────────┐   │
                  │  Stok    │◀──┘   inventory MCP → stok? yoksa TASLAK tedarik
                  └────┬─────┘
                       ▼
                  ┌──────────┐
                  │ Aksiyon  │  workorder MCP → iş emri + teknisyen ataması
                  └────┬─────┘
                       ▼
                  ┌──────────┐
                  │ Rapor    │  reportlab → outputs/report_<vaka>.pdf
                  └────┬─────┘
                       ▼
                  ┌──────────┐
                  │ Bildirim │  notification MCP → mail + Slack TASLAĞI (göndermez)
                  └────┬─────┘
                       ▼
                      END
```

**Koşullu adımlar:**
- **Görüntü ajanı** yalnızca sensör güveni eşiğin (`CONFIDENCE_THRESHOLD=0.65`) **altındaysa** çalışır.
- **Stok ajanı** yalnızca çözüm **parça gerektiriyorsa** çalışır.

---

## 2. Hangi ajan → hangi MCP server?

| Ajan (dosya) | Bağlı MCP server | Kullandığı MCP araçları | Model çağrısı |
|---|---|---|---|
| `agents/sensor_agent.py` | — (yok) | — | LLM (özet) |
| `agents/vision_agent.py` | — (yok) | — | **Vision** modeli |
| `agents/root_cause_agent.py` | **docs** | `search_manuals`, `lookup_fault_code` | LLM + RAG (embedding) |
| `agents/inventory_agent.py` | **inventory** | `check_inventory`, `create_procurement_request` | — |
| `agents/action_agent.py` | **workorder** | `create_work_order`, `list_technicians`, `assign_technician` | — |
| `agents/report_agent.py` | — (yok) | — | — |
| `agents/notification_agent.py` | **notification** | `draft_email`, `draft_slack` | LLM (taslak metni) |

Ajanlar MCP araçlarına **doğrudan değil**, `mcp_client.py` içindeki `MCPToolHub`
üzerinden erişir. Hub, `langchain-mcp-adapters` ile her server'ı **stdio** üzerinden
bağlar ve araçları LangChain `tool` nesneleri olarak yükler (ajanlara "tool olarak bağlanır").

### ReAct modu (LLM araçları kendi çağırır)
`inventory` ve `action` ajanları iki modda çalışır (`config.AGENT_MODE`):

- **`react`** (varsayılan): MCP araçları bir `ChatBedrockConverse` (AWS Bedrock
  Converse API) modeline **bind** edilir ve
  ajan, `langchain.agents.create_agent` ile kurulan bir **ReAct döngüsünde** hangi
  aracı ne zaman çağıracağına **kendisi karar verir**. Çalışma günlüğünde her satır
  `[LLM] check_inventory({...}) çağrıldı` gibi görünür — yani çağrıyı model yaptı.
  Çalıştıktan sonra ajan, transcript'teki **gerçek tool sonuçlarından** durumu yeniden
  kurar. Model bir adımı atlarsa (ör. stok 0 iken tedarik taslağını açmazsa)
  deterministik bir **güvenlik ağı** eksiği tamamlar ve bunu `(guvenlik agi)` olarak loglar.
- **`direct`**: ajan araçları deterministik (kod akışı) çağırır — en temiz/öngörülebilir mod.

```bash
AGENT_MODE=react  python main.py C      # LLM araçları kendi çağırır (varsayılan)
AGENT_MODE=direct python main.py C      # deterministik
```
> Not: ReAct'te lokal model bazen `create_work_order`'ı iki kez çağırabilir; harvest
> mantığı atanan iş emrini doğru seçer, sonuç tutarlıdır. Kusursuz/öngörülebilir akış
> için `direct` modu kullanılabilir.

### MCP server'lar (`mcp_servers/`)
| Server | Araçlar | Veri kaynağı |
|---|---|---|
| `inventory_mcp_server.py` | `check_inventory(part_code)`, `create_procurement_request(part_code, qty, reason)`, `list_low_stock()` | `data/inventory.json` |
| `workorder_mcp_server.py` | `create_work_order(...)`, `assign_technician(...)`, `list_technicians(skill?)`, `get_work_order(id)` | `data/technicians.json` + `outputs/work_orders.json` |
| `notification_mcp_server.py` | `draft_email(to, subject, body)`, `draft_slack(channel, body)` — **sadece TASLAK** | — |
| `docs_mcp_server.py` (ops.) | `search_manuals(query, k?)`, `lookup_fault_code(code)` — **RAG MCP arkasında** | `data/manuals/*.md` + ChromaDB |

---

## 3. Kritik kurallar (uygulanışı)

- **Koşullu adımlar:** Görüntü/Stok, LangGraph `add_conditional_edges` ile gereksizse atlanır (`orchestrator/graph.py`).
- **Otomatik side-effect yok (insan-onaylı aksiyon):** Orkestratörün otomatik akışı yalnızca **taslak** üretir — `notification.draft_email/draft_slack` `status=draft_only`, `create_procurement_request` `status=draft`. Gerçek aksiyonlar (mail gönderimi, PO açma) yalnızca operatör arayüzden **onayladığında** `notification.send_email` / `inventory.submit_procurement_request` ile yapılır (backend API, `server/api.py`). Yani hiçbir şey otomatik gönderilmez/sipariş edilmez; insan onayı kapısı korunur.
- **Tek model arayüzü:** Tüm LLM/vision/embedding çağrıları `llm_client.py` arkasında. Başka bir model backend'ine geçiş tek dosyada.
- **AWS Bedrock backend:** Model çağrıları `boto3` `bedrock-runtime` ile AWS Bedrock'a gider; MCP süreçleri stdio ile lokal kalır. Çevrimdışı test için `MOCK_LLM=1`.

---

## 4. Kurulum

### 4.1 AWS Bedrock
Model çağrıları (metin / vision / embedding) **AWS Bedrock** üzerinden yapılır. Bunun için:

1. **Bedrock erişimi:** AWS hesabınızda ilgili foundation modellerine (Anthropic Claude
   ve Amazon Titan Embeddings) **model erişimi** açık olmalıdır (AWS Console → Bedrock →
   Model access).
2. **AWS kimlik bilgileri:** `boto3` **standart AWS kimlik sağlayıcı zinciri** üzerinden
   çözülür — kod içine kimlik bilgisi gömülmez. Aşağıdakilerden herhangi biri yeterlidir:
   - Ortam değişkenleri: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (+ gerekiyorsa `AWS_SESSION_TOKEN`)
   - Paylaşılan yapılandırma/kimlik dosyaları: `~/.aws/config`, `~/.aws/credentials` (ör. `aws configure`)
   - IAM rolleri (EC2/ECS/Lambda gibi ortamlarda otomatik)

#### Bedrock yapılandırması (`config.py` / ortam değişkenleri)
Tüm Bedrock ayarları `config.py`'de merkezîdir ve ortam değişkenleriyle geçersiz kılınabilir:

| Ortam değişkeni | Açıklama | Varsayılan |
|---|---|---|
| `BEDROCK_REGION` | Bedrock çağrıları için AWS bölgesi | `us-east-1` |
| `BEDROCK_CHAT_MODEL_ID` | Metin / akıl yürütme modeli | `anthropic.claude-3-5-sonnet-20240620-v1:0` (Claude 3.5 Sonnet) |
| `BEDROCK_VISION_MODEL_ID` | Multimodal / vision modeli | `anthropic.claude-3-5-sonnet-20240620-v1:0` (Claude 3.5 Sonnet) |
| `BEDROCK_EMBED_MODEL_ID` | RAG embedding modeli | `amazon.titan-embed-text-v2:0` (Titan Text Embeddings V2) |

```bash
# Örnek: bölge ve modelleri geçersiz kıl
export BEDROCK_REGION=us-east-1
export BEDROCK_CHAT_MODEL_ID=anthropic.claude-3-5-sonnet-20240620-v1:0
export BEDROCK_VISION_MODEL_ID=anthropic.claude-3-5-sonnet-20240620-v1:0
export BEDROCK_EMBED_MODEL_ID=amazon.titan-embed-text-v2:0
```

> **RAG indeksini yeniden oluşturun (önemli):** Embedding modeli değiştiği için vektör
> boyutu da değişti (Ollama `nomic-embed-text` **768** boyut → Titan **1024** boyut).
> Eski Chroma indeksini yeni boyutla karıştırmak benzerlik aramasını bozar. Bedrock'a
> ilk geçişte indeksi yeniden oluşturun: `retriever.build(force=True)` çağırın **veya**
> `rag/.chroma` klasörünü silin (sonraki çalıştırmada yeniden indekslenir).

### 4.2 Python ortamı
```bash
cd ariza-bakim-orkestrator
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## 5. Çalıştırma

### 5.1 Demo veri setini üret (zaten üretildi; tekrar için)
```bash
python data/generate_data.py
```
Üretir: `data/sensor_data/case_{A,B,C}.csv`, `data/images/*.png`,
`data/manuals/*.md`, `data/inventory.json`, `data/technicians.json`.

### 5.2 MCP server'ları (manuel başlatma gerekMEZ)
MCP server'ları orkestratör **otomatik** olarak stdio alt-süreç olarak başlatır
(`config.MCP_SERVERS`). Yine de tek tek elle test etmek isterseniz:
```bash
python mcp_servers/inventory_mcp_server.py      # stdio bekler (Ctrl-C ile çıkın)
```

### 5.3 Uçtan uca demo
```bash
python main.py A      # Vaka A (sensör net → görüntü atlanır, parça yok)
python main.py B      # Vaka B (multimodal → parça stokta)
python main.py C      # Vaka C (multimodal → tedarik onayı)
python main.py all    # üçünü sırayla
```

Her adım loglanır: hangi ajan **çağrıldı/atlandı + neden**, hangi **MCP aracı** çağrıldı.
PDF raporlar `outputs/report_<vaka>.pdf` altına yazılır.

### 5.4 Web arayüzü (React + FastAPI)

Arayüz ayrı bir **React (Vite)** SPA; backend bir **FastAPI** katmanı (`server/api.py`).
Orkestratör değişmedi — API yalnızca onu çağırır ve **insan-onaylı gerçek aksiyonları**
(tedarik onayı, e-posta gönderimi) tetikler.

**1) Backend (terminal 1):**
```bash
source .venv/bin/activate
uvicorn server.api:app --reload --port 8000      # veya: python server/api.py
```

**2) Frontend (terminal 2):**
```bash
cd frontend
npm install        # ilk seferde
npm run dev        # http://localhost:5173
```
Tarayıcıda **http://localhost:5173** açılır (`/api` istekleri otomatik :8000'e proxylenir).
Soldan **vaka** (A/B/C) ve **mod** (ReAct / Direct) seçip **Çalıştır**'a basın. Arayüz:
koşullu akış, sensör güven skoru, operatör fotoğrafı + vision bulgusu, RAG kök-neden,
stok/tedarik tablosu, iş emri kartı, mail/Slack önizlemesi, PDF indirme ve tam günlük.

#### Multimodal: fotoğrafı kullanıcı yükler (yeni)
Sensör güveni eşiğin **altındaysa** otomatik teşhis yetersizdir; sistem akışı durdurup
operatöre **"arızalı ekipmanın fotoğrafını yükleyin"** mesajı gösterir. Operatör fotoğrafı
yükledikten sonra görüntü (vision) analizinden itibaren akış tamamlanır. Güven yüksekse
(Vaka A) görüntü gerekmez, akış doğrudan uçtan uca çalışır. Backend bunu iki fazda yapar:
`POST /api/run` (sensör → `status=awaiting_image` ya da `complete`) ve
`POST /api/runs/{id}/upload-image` (yüklenen fotoğrafla tamamla). Demoda
`data/images/*.png` görselleri referans olarak kullanılabilir.

> **Not:** Manuel/veri dosyalarını (`data/manuals/*.md`) değiştirirseniz **veya** embedding
> modeli değişti ise (örn. Bedrock'a geçiş — bkz. [4.1](#41-aws-bedrock)) RAG indeksini
> yenilemek için `rag/.chroma` klasörünü silin (ya da `retriever.build(force=True)` çağırın);
> bir sonraki çalıştırmada yeniden indekslenir.

#### İnsan-onaylı gerçek aksiyonlar (yeni)
Otomatik akış hâlâ yalnızca **taslak** üretir (otomatik side-effect yok). Operatör arayüzden:
- **✓ Tedarik talebini onayla** → `inventory.submit_procurement_request` çağrılır; taslak,
  resmi bir **PO**'ya (`status=submitted`) yükselir ve `outputs/procurement_requests.json`'a yazılır.
- **📤 E-postayı onayla ve gönder** → `notification.send_email` çağrılır; mail **gerçekten
  SMTP ile gönderilir**. Her gönderim `outputs/sent_emails/*.eml` olarak arşivlenir (denetim izi).

#### SMTP ayarları (gerçek e-posta)
`SMTP_HOST` boşken gönderim yapılmaz, durum `not_configured` döner (akış kırılmaz).
Gerçek gönderim için backend'i şu env'lerle başlatın:
```bash
export SMTP_HOST=smtp.ornek.com
export SMTP_PORT=587                         # 465 ise otomatik SSL
export SMTP_USER=kullanici  SMTP_PASS=parola
export SMTP_FROM="ariza-orkestrator@fabrika.local"
export SMTP_TO_OVERRIDE="test@ornek.com"     # opsiyonel: demo güvenliği için tüm maili buraya yönlendir
uvicorn server.api:app --port 8000
```

### 5.5 Modelsiz / kimlik bilgisiz hızlı test (opsiyonel)
AWS Bedrock erişimi (kimlik bilgileri / ağ) yokken deterministik mock ile akışı
çevrimdışı görmek için:
```bash
MOCK_LLM=1 python main.py all
```
Mock modunda `LLMClient` hiçbir Bedrock çağrısı yapmaz; `chat`, `vision` ve `embed`
deterministik yanıtlar döndürür (AWS kimlik bilgisi gerekmez).

---

## 6. Demo vakaları (beklenen davranış)

| Vaka | Sensör güveni | Görüntü | Hata kodu | Çözüm | Parça | Stok | Aksiyon |
|---|---|---|---|---|---|---|---|
| **A** | **1.00 (yüksek)** | ATLANIR | CONV-MOT-IMB-01 | hizalama ayarı | yok | atlanır | WO + hizalama teknisyeni |
| **B** | 0.56 (düşük) | yağ sızıntısı | ROB-RED-VIB-02 | keçe değişimi | SEAL-RED-204 (+yağ) | **VAR (depodan)** | WO + redüktör teknisyeni |
| **C** | 0.40 (düşük) | rulman aşınması | PRESS-BRG-OVH-03 | rulman değişimi | BRG-6209-2RS | **0 → TASLAK tedarik (onay)** | kritik WO + rulman teknisyeni |

Güven skoru sensör ajanında **FFT spektral tepe baskınlığı + sıcaklık trendi**nden
hesaplanır: net tek-tepeli imza → yüksek güven (A); çok-tepeli/gürültülü → düşük (B, C).

---

## 7. Proje yapısı

```
ariza-bakim-orkestrator/
├── config.py                 # model kimlikleri (Bedrock), yollar, eşik, MCP server tanımları, AGENT_MODE
├── llm_client.py             # TEK model arayüzü (chat / vision / embed) — AWS Bedrock + MOCK
├── mcp_client.py             # MCPToolHub — server'lara stdio ile bağlanır
├── pipeline.py               # vaka tanımları + run_single (CLI ve UI ortak)
├── main.py                   # CLI: vaka seç, uçtan uca çalıştır, logla
├── server/api.py             # FastAPI backend (run + onay + gönder + PDF/görsel)
├── frontend/                 # React (Vite) SPA — arayüz
│   └── src/ (App.jsx, components.jsx, api.js, styles.css)
├── requirements.txt
├── agents/                   # her ajan ayrı modül
│   ├── sensor_agent.py       │ vision_agent.py     │ root_cause_agent.py
│   ├── inventory_agent.py    │ action_agent.py     │ report_agent.py
│   ├── notification_agent.py │ react_runner.py     # ReAct döngüsü + tool harvest
├── mcp_servers/              # lokal MCP server'lar (FastMCP, stdio)
│   ├── inventory_mcp_server.py    │ workorder_mcp_server.py
│   ├── notification_mcp_server.py │ docs_mcp_server.py
├── orchestrator/
│   ├── state.py              # LangGraph state + ajan bağlamı + log yardımcısı
│   └── graph.py              # koşullu graph (orkestratör)
├── rag/
│   └── retriever.py          # ChromaDB + Bedrock Titan embedding (yoksa numpy-cosine fallback)
├── data/
│   ├── generate_data.py      # demo veri üretici
│   ├── sensor_data/  images/  manuals/
│   ├── inventory.json  technicians.json
└── outputs/                  # PDF raporlar + work_orders.json
```

---

## 8. Notlar / sınırlamalar

- **State kalıcılığı:** `langchain-mcp-adapters` her araç çağrısında yeni bir stdio
  oturumu açtığı için, iş emirleri bellek yerine `outputs/work_orders.json`'a yazılır
  (create + assign çağrıları arasında durum korunsun diye).
- **RAG yedeği:** ChromaDB kurulamazsa `rag/retriever.py` otomatik numpy-cosine
  benzerliğine düşer; embedding yine AWS Bedrock (Titan) üzerinden üretilir.
- **Vision modeli yorumu** demo görselindeki büyük etiketi okur (gerçek foto da çalışır).
- Modeller belirleyici değildir; çıktı metinleri çalıştırmadan çalıştırmaya
  küçük farklılık gösterebilir, ancak yönlendirme kararları (güven/parça) deterministiktir.
