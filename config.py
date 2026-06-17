"""Merkezi konfigürasyon. Tüm sabitler ve model adları buradan okunur.

Model çağrıları AWS Bedrock üzerinden yapılır (bölge ve model kimlikleri aşağıda).
AWS kimlik bilgileri standart credential provider zinciri ile çözülür. MOCK_LLM
modu, AWS kimlik bilgisi olmadan offline test çalıştırmaya izin verir.
Ortam değişkenleriyle override edilebilir, ama varsayılanlar demo için hazırdır.
"""
from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Yollar
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
SENSOR_DIR = DATA_DIR / "sensor_data"
IMAGE_DIR = DATA_DIR / "images"
MANUAL_DIR = DATA_DIR / "manuals"
OUTPUT_DIR = ROOT / "outputs"
CHROMA_DIR = ROOT / "rag" / ".chroma"

INVENTORY_JSON = DATA_DIR / "inventory.json"
TECHNICIANS_JSON = DATA_DIR / "technicians.json"

for _d in (SENSOR_DIR, IMAGE_DIR, MANUAL_DIR, OUTPUT_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# AWS Bedrock (aktif model backend)
# ---------------------------------------------------------------------------
# Tüm model çağrıları (chat, vision, embedding) AWS Bedrock üzerinden yapılır.
# Bölge ve model kimlikleri ortam değişkenleriyle override edilebilir; aksi
# halde aşağıdaki varsayılanlar kullanılır. AWS kimlik bilgileri standart AWS
# credential provider zinciri ile çözülür (kodda saklanmaz).
#
# Varsayılanlar Amazon Nova (chat + vision) ve Titan Embeddings V2'dir. Nova,
# Converse API ile çalışır, çoklu-bölge (cross-region) "us." inference profile
# kimlikleri kullanır ve metin + görüntü (multimodal) destekler. Erişiminiz olan
# başka bir model varsa (ör. Claude) ortam değişkenleriyle override edebilirsiniz.
BEDROCK_REGION = os.getenv("BEDROCK_REGION", "us-west-2")
BEDROCK_CHAT_MODEL_ID = os.getenv(
    "BEDROCK_CHAT_MODEL_ID", "us.amazon.nova-lite-v1:0")
BEDROCK_VISION_MODEL_ID = os.getenv(
    "BEDROCK_VISION_MODEL_ID", "us.amazon.nova-lite-v1:0")
BEDROCK_EMBED_MODEL_ID = os.getenv(
    "BEDROCK_EMBED_MODEL_ID", "amazon.titan-embed-text-v2:0")

LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.1"))

# ---------------------------------------------------------------------------
# Ollama / Lokal modeller (DORMANT - artık Bedrock backend tarafından kullanılmıyor)
# ---------------------------------------------------------------------------
# Aşağıdaki değerler eski Ollama backend'ine aittir ve Bedrock'a geçişten sonra
# LLMClient tarafından KULLANILMAMAKTADIR. Geriye dönük referans için bırakılmıştır.
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")

# Metin/akıl yürütme modeli (tool-calling destekli bir model seçin)
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:7b")
# Görüntü (vision) modeli. NOT: llama3.2-vision (mllama mimarisi) eski Ollama
# surumlerinde yuklenemiyor; gemma4 multimodal calistigi icin varsayilan o.
# llava / qwen2.5vl gibi modeller de pull edilirse buradan secilebilir.
VISION_MODEL = os.getenv("VISION_MODEL", "gemma4:latest")
# Embedding modeli (RAG)
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text:latest")

# MOCK mod: Ollama yoksa veya hızlı test için deterministik sahte cevaplar üretir.
# "1"/"true" => model çağrıları gerçek Ollama yerine kural-tabanlı taklit ile yanıtlanır.
MOCK_LLM = os.getenv("MOCK_LLM", "0").lower() in ("1", "true", "yes")

# ---------------------------------------------------------------------------
# Orkestrasyon eşikleri
# ---------------------------------------------------------------------------
# Sensör güven skoru bu eşiğin ALTINDA ise görüntü ajanı (multimodal) devreye girer.
CONFIDENCE_THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", "0.65"))

# Araç-kullanan ajanlarin (stok, aksiyon) calisma modu:
#   "react"  -> LLM, kendisine BAGLI MCP araclarini ReAct dongusunde kendisi cagirir
#   "direct" -> ajan MCP araclarini deterministik (kod akisi) cagirir
# Lokal modeller arac-cagrimda bazen adim atlar; "react" modunda guvenlik agi devreye girer.
AGENT_MODE = os.getenv("AGENT_MODE", "react").lower()

# ---------------------------------------------------------------------------
# Bildirim / SMTP (gerçek e-posta gönderimi)
# ---------------------------------------------------------------------------
# Demo bilinçli olarak "taslak" üretir; ama onay sonrası GERÇEK gönderim için
# aşağıdaki SMTP ayarları kullanılır. Üretimde bir kurumsal SMTP relay'i girilir.
# Hiçbiri zorunlu değildir — SMTP_HOST boşsa send_email "yapılandırılmadı" döner.
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
SMTP_FROM = os.getenv("SMTP_FROM", SMTP_USER or "ariza-orkestrator@fabrika.local")
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "1").lower() in ("1", "true", "yes")
# Demo güvenliği: gerçek alıcı yerine tüm mailleri buraya yönlendir (opsiyonel).
SMTP_TO_OVERRIDE = os.getenv("SMTP_TO_OVERRIDE", "")

# Onaylı tedarik taleplerinin (PO) kalıcı kaydı.
PROCUREMENT_JSON = OUTPUT_DIR / "procurement_requests.json"
SENT_EMAILS_DIR = OUTPUT_DIR / "sent_emails"
RUNS_DIR = OUTPUT_DIR / "runs"
for _d2 in (SENT_EMAILS_DIR, RUNS_DIR):
    _d2.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# MCP server tanımları (stdio ile başlatılır)
# ---------------------------------------------------------------------------
# Her server ayrı bir python süreci olarak stdio üzerinden konuşur.
# MCP server'lari, bu projeyi calistiran AYNI Python yorumlayicisiyla baslat
# (venv'deki bagimliliklar subprocess'te de bulunsun diye sys.executable).
import sys as _sys  # noqa: E402

PYTHON = os.getenv("PYTHON_BIN", _sys.executable)

# MCP stdio alt-surecleri VARSAYILAN olarak yalnizca guvenli bir env alt kumesi alir
# (mcp SDK get_default_environment). SMTP_*, OLLAMA_* gibi ozel ayarlarin alt-surece
# de gecmesi icin tam ortami acikca aktariyoruz.
_MCP_ENV = os.environ.copy()


def _srv(script: str) -> dict:
    return {
        "command": PYTHON,
        "args": [str(ROOT / "mcp_servers" / script)],
        "transport": "stdio",
        "env": _MCP_ENV,
    }


MCP_SERVERS = {
    "inventory": _srv("inventory_mcp_server.py"),
    "workorder": _srv("workorder_mcp_server.py"),
    "notification": _srv("notification_mcp_server.py"),
    "docs": _srv("docs_mcp_server.py"),
}

# ---------------------------------------------------------------------------
# AgentCore (bulut MCP) — HIBRIT yonlendirme
# ---------------------------------------------------------------------------
# Dis-sistem MCP server'larinin bir kismi AWS Bedrock AgentCore Runtime'a deploy
# edilmistir (IAM/SigV4 ile korunan streamable-http endpoint'leri). MCPToolHub,
# MCP_BACKEND="hybrid" iken her arac cagrisini once BULUTA dener (arac orada varsa),
# yoksa LOKAL stdio'ya duser. Boylece check_inventory / create_procurement_request /
# tum workorder araclari / draft_email GERCEKTEN AgentCore'dan gelir; bulutta olmayan
# insan-onayli aksiyonlar (submit_procurement_request, send_email), draft_slack ve
# RAG (docs) lokal kalir. Bulut baglanti kurulamazsa sessizce lokale dusulur.
#   MCP_BACKEND=hybrid  -> bulut-once, lokal yedek (varsayilan)
#   MCP_BACKEND=local   -> yalnizca lokal stdio (eski davranis)
#   MCP_BACKEND=cloud   -> bulut-once (hybrid ile ayni; ama lokal yedek yine vardir)
MCP_BACKEND = os.getenv("MCP_BACKEND", "hybrid").lower()

# Deploy edilmis runtime ARN'leri (agentcore/ deploy ciktisi; env ile override).
AGENTCORE_RUNTIME_ARNS = {
    "inventory": os.getenv(
        "INVENTORY_RUNTIME_ARN",
        "arn:aws:bedrock-agentcore:us-west-2:951955329290:runtime/inventory_mcp_server-1IlzQQ69q7"),
    "workorder": os.getenv(
        "WORKORDER_RUNTIME_ARN",
        "arn:aws:bedrock-agentcore:us-west-2:951955329290:runtime/workorder_mcp_server-6167sRAjNf"),
    "notification": os.getenv(
        "NOTIFICATION_RUNTIME_ARN",
        "arn:aws:bedrock-agentcore:us-west-2:951955329290:runtime/notification_mcp_server-7WuGPrARRF"),
}
AGENTCORE_SERVICE = "bedrock-agentcore"
