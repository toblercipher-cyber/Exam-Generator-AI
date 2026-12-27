"""The 7 LangGraph nodes: retrieve, reader, writer, harness, rewrite_query, refusal, hitl_review."""
import json
import logging
import re
from functools import lru_cache
from typing import Any

from langchain_core.runnables import Runnable
from langgraph.types import interrupt
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.embeddings import embed_queries
from app.core.llm_factory import get_structured_llm
from app.db import queries
from app.graph import prompts as P
from app.graph.schemas import (
    ExamBlueprint, GeneratedPaper, HarnessVerdict, ReaderOutput, RewrittenQueries,
)
from app.graph.state import GraphState

log = logging.getLogger(__name__)
REFUSAL_MESSAGE = "Data not found in uploaded PDFs."
MIN_QUOTE_CHARS = 12


@lru_cache
def _llm(schema: type[BaseModel]) -> Runnable:
    return get_structured_llm(schema)


def _ask(schema: type[BaseModel], system: str, human: str) -> Any:
    out = _llm(schema).invoke([("system", system), ("human", human)])
    if out is None:
        raise ValueError(f"LLM returned no parsable {schema.__name__}.")
    return out


def _err(e: Exception) -> str:
    return f"{type(e).__name__}: {str(e)[:200]}"


def _bp(state: GraphState) -> ExamBlueprint:
    return ExamBlueprint.model_validate(state["blueprint"])


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().strip("\"'“”‘’…. ").lower()


def initial_queries(bp: ExamBlueprint, teacher_prompt: str) -> list[str]:
    return [f"{i.topic_hint} {teacher_prompt}" if i.topic_hint else teacher_prompt for i in bp.clo_distribution]


# 1. retrieve_node -----------------------------------------------------------
def retrieve_node(state: GraphState) -> dict[str, Any]:
    bp, s = _bp(state), get_settings()
    search = state.get("search_queries") or initial_queries(bp, state["teacher_prompt"])
    model, vectors = embed_queries(search, bp.course_code, bp.paper_type)
    excluded = list(state.get("used_chunk_ids") or [])
    chunks: list[dict[str, Any]] = []
    missing: list[str] = []
    for item, q, vec in zip(bp.clo_distribution, search, vectors, strict=True):
        rows = queries.hybrid_match_chunks(q, vec, bp.course_code, bp.paper_type, excluded, s.chunks_per_clo, model)
        if not rows:
            missing.append(item.clo)
            continue
        excluded += [r["id"] for r in rows]  # Distinct chunks per CLO
        chunks += [{"id": r["id"], "document_id": r["document_id"], "clo": item.clo,
                    "page_number": r["page_number"], "content": r["content"]} for r in rows]

    if missing:
        return {"search_queries": search, "retrieved_chunks": [],
                "harness_errors": [f"No PDF material retrieved for {', '.join(missing)}."]}
    names = queries.get_document_names(sorted({c["document_id"] for c in chunks}))
    for c in chunks:
        c["source_pdf"] = names.get(c.pop("document_id"), "unknown.pdf")
    return {"search_queries": search, "retrieved_chunks": chunks}


# 2. reader_node (Agent 1) ---------------------------------------------------
def reader_node(state: GraphState) -> dict[str, Any]:
    chunks = "\n\n".join(
        f"[{c['clo']} | {c['source_pdf']} | p.{c['page_number']}]\n{c['content']}" for c in state["retrieved_chunks"]
    )
    try:
        out: ReaderOutput = _ask(ReaderOutput, P.READER_SYSTEM, P.READER_HUMAN.format(
            paper_type=state["paper_type"], teacher_prompt=state["teacher_prompt"], chunks=chunks))
        return {"extracted_facts": [f.model_dump() for f in out.facts]}
    except Exception as e:  # All 3 providers failed -> let harness route to retry
        log.warning("Reader failed: %s", _err(e))
        return {"extracted_facts": [], "harness_errors": [f"Reader failed: {_err(e)}"]}


# 3. writer_node (Agent 2) ---------------------------------------------------
def writer_node(state: GraphState) -> dict[str, Any]:
    facts = state.get("extracted_facts") or []
    if not facts:
        return {"draft_paper": None}
    bp = _bp(state)
    subparts = "\n".join(f"{x.subpart_id}|{x.marks}|{x.clo}|{x.plo or 'null'}" for x in bp.subparts())
    fact_lines = "\n".join(
        f"- [{f['clo']}|{f['kind']}|{f['source_pdf']}|p.{f['page_number']}] {f['content']} || quote: \"{f['exact_quote']}\""
        for f in facts
    )
    notes = [*(state.get("harness_errors") or [])]
    if state.get("teacher_feedback"):
        notes.append(f"Teacher feedback on previous variant: {state['teacher_feedback']}")
    corrections = ("\nFix these issues:\n- " + "\n- ".join(notes)) if notes else ""
    try:
        paper: GeneratedPaper = _ask(
            GeneratedPaper,
            P.WRITER_SYSTEM.format(paper_type=bp.paper_type),
            P.WRITER_HUMAN.format(teacher_prompt=state["teacher_prompt"], total_marks=bp.total_marks,
                                  question_totals=json.dumps(bp.question_totals()), subparts=subparts,
                                  facts=fact_lines, corrections=corrections),
        )
        return {"draft_paper": paper.model_dump()}
    except Exception as e:
        log.warning("Writer failed: %s", _err(e))
        return {"draft_paper": None, "harness_errors": [f"Writer failed: {_err(e)}"]}


# 4. harness_node (Agent 3) --------------------------------------------------
def python_checks(paper: GeneratedPaper, bp: ExamBlueprint, chunks: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    if paper.paper_type != bp.paper_type:
        errors.append(f"paper_type must be {bp.paper_type}.")
    grand = sum(q.total_marks for q in paper.questions)
    if grand != bp.total_marks or paper.total_marks != bp.total_marks:
        errors.append(f"Grand total is {grand} (declared {paper.total_marks}); blueprint requires {bp.total_marks}.")

    got: dict[str, Any] = {}
    for q in paper.questions:
        if q.total_marks != sum(sp.marks for sp in q.subparts):
            errors.append(f"{q.question_number}: total_marks != sum of its subparts.")
        for sp in q.subparts:
            if sp.subpart_id in got:
                errors.append(f"{sp.subpart_id}: duplicated.")
            if not sp.subpart_id.startswith(q.question_number):
                errors.append(f"{sp.subpart_id}: placed under {q.question_number}.")
            got[sp.subpart_id] = sp

    for spec in bp.subparts():
        sp = got.pop(spec.subpart_id, None)
        if sp is None:
            errors.append(f"{spec.subpart_id}: missing.")
            continue
        if (sp.marks, sp.clo, sp.plo) != (spec.marks, spec.clo, spec.plo):
            errors.append(f"{spec.subpart_id}: expected marks={spec.marks}, clo={spec.clo}, plo={spec.plo}; "
                          f"got marks={sp.marks}, clo={sp.clo}, plo={sp.plo}.")
        if sum(r.marks for r in sp.rubric) != sp.marks:
            errors.append(f"{spec.subpart_id}: rubric marks sum to {sum(r.marks for r in sp.rubric)}, not {sp.marks}.")
        quote = _norm(sp.exact_quote)
        page_texts = [_norm(c["content"]) for c in chunks
                      if c["page_number"] == sp.page_number and c["source_pdf"] == sp.source_pdf]
        if len(quote) < MIN_QUOTE_CHARS or not any(quote in t for t in page_texts):
            errors.append(f"{spec.subpart_id}: exact_quote not found verbatim in {sp.source_pdf} p.{sp.page_number}.")
    errors += [f"{sid}: not in blueprint." for sid in got]
    return errors


def harness_node(state: GraphState) -> dict[str, Any]:
    if not state.get("draft_paper"):
        return {"harness_passed": False,
                "harness_errors": state.get("harness_errors") or ["Writer produced no paper (no verified facts)."]}
    bp, paper = _bp(state), GeneratedPaper.model_validate(state["draft_paper"])

    errors = python_checks(paper, bp, state["retrieved_chunks"])  # 0 tokens
    if errors:
        return {"harness_passed": False, "harness_errors": errors}

    clos = "; ".join(f"{i.clo}/{i.plo or '-'}" + (f" ({i.topic_hint})" if i.topic_hint else "") for i in bp.clo_distribution)
    qs = "\n".join(f"{sp.subpart_id} [{sp.clo}/{sp.plo or '-'}] {sp.question_text} | Evidence: \"{sp.exact_quote}\""
                   for q in paper.questions for sp in q.subparts)
    material = "\n\n".join(f"[{c['source_pdf']} | p.{c['page_number']}]\n{c['content']}" for c in state["retrieved_chunks"])
    try:
        verdict: HarnessVerdict = _ask(HarnessVerdict, P.HARNESS_SYSTEM,
                                       P.HARNESS_HUMAN.format(paper_type=bp.paper_type, clos=clos, material=material, questions=qs))
    except Exception as e:
        return {"harness_passed": False, "harness_errors": [f"Semantic check failed: {_err(e)}"]}
    if not verdict.passed:
        return {"harness_passed": False, "harness_errors": verdict.issues or ["Semantic check failed."]}
    return {"harness_passed": True, "harness_errors": []}


# 5. rewrite_query_node ------------------------------------------------------
def rewrite_query_node(state: GraphState) -> dict[str, Any]:
    bp = _bp(state)
    previous = state.get("search_queries") or initial_queries(bp, state["teacher_prompt"])
    new = previous
    try:
        out: RewrittenQueries = _ask(RewrittenQueries, P.REWRITE_SYSTEM, P.REWRITE_HUMAN.format(
            teacher_prompt=state["teacher_prompt"],
            clos=", ".join(f"{i.clo}" + (f" ({i.topic_hint})" if i.topic_hint else "") for i in bp.clo_distribution),
            queries=json.dumps(previous), errors="; ".join((state.get("harness_errors") or [])[:8])))
        if len(out.queries) == len(previous) and all(q.strip() for q in out.queries):
            new = out.queries
    except Exception as e:
        log.warning("Query rewrite failed, keeping previous queries: %s", _err(e))
    return {"search_queries": new, "retry_count": state.get("retry_count", 0) + 1}


# 6. refusal_node ------------------------------------------------------------
def refusal_node(state: GraphState) -> dict[str, Any]:
    return {"final_status": "refused", "final_message": REFUSAL_MESSAGE, "draft_paper": None}


# 7. hitl_review_node --------------------------------------------------------
def paper_chunk_ids(paper: dict[str, Any] | None, chunks: list[dict[str, Any]]) -> list[str]:
    """IDs of chunks actually quoted by the paper (locked so later variants never reuse them)."""
    if not paper:
        return []
    quotes = [_norm(sp["exact_quote"]) for q in paper["questions"] for sp in q["subparts"]]
    return [c["id"] for c in chunks if any(qt and qt in _norm(c["content"]) for qt in quotes)]


def hitl_review_node(state: GraphState) -> dict[str, Any]:
    payload = interrupt({"paper": state["draft_paper"], "variant_number": state["variant_number"],
                         "status": "pending_review"})
    decision = payload.get("decision")
    feedback = payload.get("feedback", "") or ""
    used = sorted(set(state.get("used_chunk_ids") or [])
                  | set(paper_chunk_ids(state.get("draft_paper"), state.get("retrieved_chunks") or [])))
    if decision == "approve":
        return {"teacher_decision": "approve", "teacher_feedback": feedback,
                "used_chunk_ids": used, "final_status": "approved"}
    return {  # reject -> fresh variant with feedback and carried-over exclusions
        "teacher_decision": "reject", "teacher_feedback": feedback, "used_chunk_ids": used,
        "variant_number": state["variant_number"] + 1, "retry_count": 0, "harness_errors": [],
        "search_queries": [], "draft_paper": None, "final_status": "pending_review",
    }
