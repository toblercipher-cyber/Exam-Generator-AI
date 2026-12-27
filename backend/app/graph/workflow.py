"""7-node LangGraph workflow with 3 conditional edges and HITL interrupt()."""
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.core.config import get_settings
from app.graph.nodes import (
    harness_node, hitl_review_node, reader_node, refusal_node, retrieve_node, rewrite_query_node, writer_node,
)
from app.graph.state import GraphState


def _retry_or_refuse(state: GraphState) -> str:
    return "rewrite_query_node" if state.get("retry_count", 0) < get_settings().max_retries else "refusal_node"


def route_after_retrieve(state: GraphState) -> str:
    return "reader_node" if state.get("retrieved_chunks") else _retry_or_refuse(state)


def route_after_harness(state: GraphState) -> str:
    return "hitl_review_node" if state.get("harness_passed") else _retry_or_refuse(state)


def route_after_hitl(state: GraphState) -> str:
    return END if state.get("teacher_decision") == "approve" else "retrieve_node"


def build_graph(checkpointer: BaseCheckpointSaver) -> CompiledStateGraph:
    g = StateGraph(GraphState)
    for name, fn in {
        "retrieve_node": retrieve_node, "reader_node": reader_node, "writer_node": writer_node,
        "harness_node": harness_node, "rewrite_query_node": rewrite_query_node,
        "refusal_node": refusal_node, "hitl_review_node": hitl_review_node,
    }.items():
        g.add_node(name, fn)

    g.add_edge(START, "retrieve_node")
    g.add_conditional_edges("retrieve_node", route_after_retrieve,
                            ["reader_node", "rewrite_query_node", "refusal_node"])
    g.add_edge("reader_node", "writer_node")
    g.add_edge("writer_node", "harness_node")
    g.add_conditional_edges("harness_node", route_after_harness,
                            ["hitl_review_node", "rewrite_query_node", "refusal_node"])
    g.add_edge("rewrite_query_node", "retrieve_node")
    g.add_conditional_edges("hitl_review_node", route_after_hitl, ["retrieve_node", END])
    g.add_edge("refusal_node", END)
    return g.compile(checkpointer=checkpointer)
