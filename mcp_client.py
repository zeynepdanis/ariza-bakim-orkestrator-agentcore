"""MCP client katmani (HIBRIT: bulut AgentCore + lokal stdio).

Ajanlar dis-sistem araclarina DOGRUDAN degil, bu MCP client uzerinden erisir.

Iki kaynak vardir:
  - LOKAL: langchain-mcp-adapters ile lokal MCP server'lari (stdio) baglanir.
  - BULUT: AWS Bedrock AgentCore Runtime'a deploy edilmis MCP server'lari, IAM (SigV4)
    imzali streamable-http oturumlariyla baglanir (config.AGENTCORE_RUNTIME_ARNS).

Yonlendirme (config.MCP_BACKEND="hybrid"): bir arac BULUTTA varsa cagri AgentCore'a,
yoksa LOKAL stdio'ya gider. Boylece hangi cagrinin nereye gittigi `routing()` ile
gorulebilir. Bulut baglanti kurulamazsa sessizce lokale dusulur (akis kirilmaz).

Kullanim:
    async with MCPToolHub() as hub:
        inv_tools = hub.tools("inventory")          # {tool_adi: BaseTool} (bulut oncelikli)
        res = await hub.call("inventory", "check_inventory", part_code="SEAL-RED-204")
        print(hub.routing())                          # {server: {tool: "cloud"|"local"}}
"""
from __future__ import annotations

import contextlib
import json
import sys
from typing import Any
from urllib.parse import quote

from langchain_mcp_adapters.client import MultiServerMCPClient

import config


def _unwrap(result: Any) -> Any:
    """MCP arac cevabini sade Python nesnesine cevirir.

    langchain-mcp-adapters bir icerik blogu listesi dondurebilir:
        [{"type": "text", "text": "<json>"}]
    Bunu parse edip dict/list olarak verir. Duz string'ler de JSON ise parse edilir.
    """
    if isinstance(result, list) and result and isinstance(result[0], dict) and "text" in result[0]:
        texts = [b.get("text", "") for b in result if b.get("type", "text") == "text"]
        joined = "\n".join(texts)
        try:
            return json.loads(joined)
        except (json.JSONDecodeError, ValueError):
            return joined
    if isinstance(result, str):
        try:
            return json.loads(result)
        except (json.JSONDecodeError, ValueError):
            return result
    return result


def _agentcore_mcp_url(agent_arn: str) -> str:
    """Runtime ARN -> AgentCore MCP invocations endpoint."""
    return (f"https://{config.AGENTCORE_SERVICE}.{config.BEDROCK_REGION}.amazonaws.com/"
            f"runtimes/{quote(agent_arn, safe='')}/invocations?qualifier=DEFAULT")


def _make_sigv4_auth():
    """Her httpx istegini AWS SigV4 ile imzalayan httpx.Auth uretir (bedrock-agentcore)."""
    import boto3
    import httpx
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest

    creds = boto3.Session().get_credentials()
    if creds is None:
        raise RuntimeError("AWS kimlik bilgisi bulunamadi (SigV4 imzalama icin gerekli).")
    frozen = creds.get_frozen_credentials()
    region, service = config.BEDROCK_REGION, config.AGENTCORE_SERVICE

    class _SigV4HttpxAuth(httpx.Auth):
        requires_request_body = True

        def auth_flow(self, request: "httpx.Request"):
            aws_req = AWSRequest(method=request.method, url=str(request.url),
                                 data=request.content or b"", headers=dict(request.headers))
            SigV4Auth(frozen, service, region).add_auth(aws_req)
            request.headers.update(dict(aws_req.headers))
            yield request

    return _SigV4HttpxAuth()


class MCPToolHub:
    """Bulut (AgentCore) + lokal (stdio) MCP araclarini birlestiren hub.

    `call`/`tools` BULUT oncelikli calisir: bir arac bulutta varsa oradan, yoksa
    lokalden. Bulut baglanti hatasi olursa otomatik lokale dusulur.
    """

    def __init__(self, servers: dict | None = None, backend: str | None = None) -> None:
        self._servers = servers or config.MCP_SERVERS
        self._backend = (backend or config.MCP_BACKEND).lower()
        self._client = MultiServerMCPClient(self._servers)
        self._by_server: dict[str, dict[str, Any]] = {}        # lokal: {server: {tool: BaseTool}}
        self._cloud_by_server: dict[str, dict[str, Any]] = {}  # bulut: {server: {tool: BaseTool}}
        self._stack: contextlib.AsyncExitStack | None = None
        self.cloud_errors: dict[str, str] = {}                 # {server: hata mesaji}

    async def __aenter__(self) -> "MCPToolHub":
        # 1) Lokal stdio araclari (her zaman yuklenir; bulut icin yedek + docs gibi
        #    yalnizca-lokal server'lar icin tek kaynak).
        for name in self._servers:
            tools = await self._client.get_tools(server_name=name)
            self._by_server[name] = {t.name: t for t in tools}

        # 2) Bulut (AgentCore) araclari — hybrid/cloud modunda.
        if self._backend in ("hybrid", "cloud"):
            await self._connect_cloud()
        return self

    async def _connect_cloud(self) -> None:
        try:
            from langchain_mcp_adapters.tools import load_mcp_tools
            from mcp import ClientSession
            from mcp.client.streamable_http import streamablehttp_client
            auth = _make_sigv4_auth()
        except Exception as exc:  # bagimlilik/kimlik yoksa: tamamen lokal calis
            self.cloud_errors["*"] = f"{type(exc).__name__}: {exc}"
            return

        self._stack = contextlib.AsyncExitStack()
        await self._stack.__aenter__()
        for name, arn in config.AGENTCORE_RUNTIME_ARNS.items():
            try:
                read, write, _ = await self._stack.enter_async_context(
                    streamablehttp_client(_agentcore_mcp_url(arn), auth=auth,
                                          timeout=60, terminate_on_close=False))
                session = await self._stack.enter_async_context(ClientSession(read, write))
                await session.initialize()
                cloud_tools = await load_mcp_tools(session)
                self._cloud_by_server[name] = {t.name: t for t in cloud_tools}
            except Exception as exc:  # bu server'a baglanilamadi -> lokal yedek devrede
                self.cloud_errors[name] = f"{type(exc).__name__}: {exc}"

    async def __aexit__(self, *exc) -> None:
        # Bulut oturumlarini kapat; lokal stdio oturumlari cagri basina yonetilir.
        if self._stack is not None:
            with contextlib.suppress(Exception):
                await self._stack.__aexit__(*exc)
            self._stack = None
        return None

    # ---- erisim yardimcilari ----
    def servers(self) -> list[str]:
        return list(self._by_server)

    def _resolve(self, server: str, tool_name: str) -> tuple[Any, str]:
        """(tool, origin) doner; bulut oncelikli."""
        ct = self._cloud_by_server.get(server, {}).get(tool_name)
        if ct is not None:
            return ct, "cloud"
        lt = self._by_server.get(server, {}).get(tool_name)
        return lt, "local"

    def origin(self, server: str, tool_name: str) -> str:
        """Bir aracin nereden cagrilacagini soyler: 'cloud' | 'local' | 'missing'."""
        tool, where = self._resolve(server, tool_name)
        return where if tool is not None else "missing"

    def tools(self, server: str) -> dict[str, Any]:
        """Server'in araclarini {ad: tool} doner; ayni adli arac bulutta varsa O kullanilir."""
        merged = dict(self._by_server.get(server, {}))
        merged.update(self._cloud_by_server.get(server, {}))  # bulut, lokali ezer
        return merged

    def tool_names(self, server: str) -> list[str]:
        return list(self.tools(server).keys())

    def routing(self) -> dict[str, dict[str, str]]:
        """Her server icin {tool: 'cloud'|'local'} yonlendirme tablosu (gozlem/log icin)."""
        out: dict[str, dict[str, str]] = {}
        for server in self._by_server:
            names = set(self._by_server.get(server, {})) | set(self._cloud_by_server.get(server, {}))
            out[server] = {n: self.origin(server, n) for n in sorted(names)}
        return out

    def cloud_servers(self) -> list[str]:
        """Buluta (AgentCore) gercekten baglanilan server'lar."""
        return [s for s, t in self._cloud_by_server.items() if t]

    async def call(self, server: str, tool_name: str, **kwargs) -> Any:
        """Belirli bir MCP aracini cagirir (bulut oncelikli, lokal yedekli)."""
        tool, where = self._resolve(server, tool_name)
        if tool is None:
            raise KeyError(f"'{server}' server'inda arac yok: {tool_name}")
        try:
            raw = await tool.ainvoke(kwargs)
        except Exception:
            # Bulut cagrisi koptuysa ayni arac lokalde varsa ona dus.
            if where == "cloud" and tool_name in self._by_server.get(server, {}):
                print(f"[mcp] bulut '{server}.{tool_name}' hata verdi -> lokale dusuldu",
                      file=sys.stderr)
                raw = await self._by_server[server][tool_name].ainvoke(kwargs)
            else:
                raise
        return _unwrap(raw)
