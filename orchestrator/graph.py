"""LangGraph orkestratoru.

Kosullu orkestra:

    START -> sensor
      sensor --(guven < esik)--> vision --> root_cause
      sensor --(guven >= esik)-----------> root_cause       [vision ATLANIR]
      root_cause --(parca gerekli)--> inventory --> action
      root_cause --(parca yok)--------------------> action  [inventory ATLANIR]
      action -> report -> notification -> END

Goruntu ve stok adimlari KOSULLU; gereksizse atlanir.
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from agents import (
    action_agent,
    inventory_agent,
    notification_agent,
    report_agent,
    root_cause_agent,
    sensor_agent,
    vision_agent,
)
from orchestrator.state import AgentContext, FaultState, logline

ORCH = "ORKESTRATOR"


def _route_after_sensor(state: FaultState) -> str:
    if state.get("vision_needed"):
        logline(ORCH, "Sensor guveni DUSUK -> GORUNTU ajani cagriliyor", "call")
        return "vision"
    logline(ORCH, "Sensor guveni YUKSEK -> GORUNTU ajani ATLANDI", "skip")
    return "root_cause"


def _route_after_root_cause(state: FaultState) -> str:
    if state.get("parts_needed"):
        logline(ORCH, f"Cozum parca gerektiriyor {state['parts_needed']} -> STOK ajani cagriliyor", "call")
        return "inventory"
    logline(ORCH, "Cozum parca gerektirmiyor -> STOK ajani ATLANDI", "skip")
    return "action"


def build_graph(ctx: AgentContext):
    g = StateGraph(FaultState)

    g.add_node("sensor", sensor_agent.make_node(ctx))
    g.add_node("vision", vision_agent.make_node(ctx))
    g.add_node("root_cause", root_cause_agent.make_node(ctx))
    g.add_node("inventory", inventory_agent.make_node(ctx))
    g.add_node("action", action_agent.make_node(ctx))
    g.add_node("report", report_agent.make_node(ctx))
    g.add_node("notification", notification_agent.make_node(ctx))

    g.add_edge(START, "sensor")
    g.add_conditional_edges("sensor", _route_after_sensor,
                            {"vision": "vision", "root_cause": "root_cause"})
    g.add_edge("vision", "root_cause")
    g.add_conditional_edges("root_cause", _route_after_root_cause,
                            {"inventory": "inventory", "action": "action"})
    g.add_edge("inventory", "action")
    g.add_edge("action", "report")
    g.add_edge("report", "notification")
    g.add_edge("notification", END)

    return g.compile()
