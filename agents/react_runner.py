"""ReAct yardimcisi: bir LLM'e bir MCP server'in araclarini BAGLAR ve LLM'in
arac cagrilarini kendi karar vererek yapmasini saglar (gercek ReAct dongusu).

`run_react(...)` ChatBedrockConverse + create_agent ile dongiyu calistirir; sonra
mesaj zincirinden GERCEKTEN cagrilan araclari (ad, args, sonuc) toplar. Boylece
kararlar LLM'e aittir; durum ise transcript'teki gercek arac sonuclarindan
yeniden kurulur.

ChatBedrockConverse, AWS Bedrock Converse API uzerinden tool/function calling
(.bind_tools) destekler; create_agent'in ihtiyac duydugu arayuzdur. Model
kimligi ve bolge LLMClient ornegi uzerinden (config) gelir; hardcode edilmez.

Bedrock modelleri zaman zaman bir adimi atlayabildigi icin cagiran ajan, eksik
kalan zorunlu adimlari deterministik bir GUVENLIK AGI ile tamamlar (ve loglar).
"""
from __future__ import annotations

from typing import Any

from langchain.agents import create_agent
from langchain_core.messages import HumanMessage
from langchain_aws import ChatBedrockConverse

from mcp_client import _unwrap


def _harvest(messages: list) -> list[dict]:
    """Mesaj zincirinden gercek arac cagrilarini ve sonuclarini cikarir."""
    # tool_call_id -> {name, args}
    calls: dict[str, dict] = {}
    for m in messages:
        for tc in getattr(m, "tool_calls", None) or []:
            calls[tc["id"]] = {"name": tc["name"], "args": tc.get("args", {})}
    invocations: list[dict] = []
    for m in messages:
        if type(m).__name__ == "ToolMessage":
            info = calls.get(getattr(m, "tool_call_id", None), {"name": getattr(m, "name", "?"), "args": {}})
            invocations.append({
                "name": info["name"],
                "args": info["args"],
                "result": _unwrap(m.content),
            })
    return invocations


async def run_react(ctx: Any, server: str, system_prompt: str, user_prompt: str) -> dict:
    """Belirli bir MCP server'in araclariyla ReAct ajani calistirir.

    Doner: {"final": <son AI metni>, "invocations": [{name,args,result}, ...]}
    """
    tools = list(ctx.hub.tools(server).values())
    model = ChatBedrockConverse(
        model=ctx.llm.chat_model,
        region_name=ctx.llm.region,
        temperature=0,
    )
    agent = create_agent(model, tools, system_prompt=system_prompt)
    res = await agent.ainvoke({"messages": [HumanMessage(content=user_prompt)]})
    msgs = res["messages"]
    final = ""
    for m in reversed(msgs):
        if type(m).__name__ == "AIMessage" and not (getattr(m, "tool_calls", None)):
            final = str(m.content)
            break
    return {"final": final, "invocations": _harvest(msgs)}


def pick(invocations: list[dict], name: str) -> list[dict]:
    """Belirli bir aracin tum cagrilarini doner."""
    return [i for i in invocations if i["name"] == name]
