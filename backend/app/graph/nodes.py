"""The 7 LangGraph nodes: retrieve, reader, writer, harness, rewrite_query, refusal, hitl_review."""
import json
import logging
import re
from difflib import SequenceMatcher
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
    DraftPaper, ExamBlueprint, GeneratedPaper, HarnessVerdict, QuestionBlock, ReaderOutput, SearchQueries, SubpartItem,
)
from app.graph.state import GraphState

log = logging.getLogger(__name__)
REFUSAL_MESSAGE = "Data not found in uploaded PDFs."
MIN_QUOTE_CHARS = 12
MIN_QUOTE_MATCH = 0.6  # How close a misquoted line must be to a real sentence to be replaced by it
BULLETS = re.compile(r"[\uf000-\uf0ff\u2022\u25cf\u25aa]")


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
    return re.sub(r"\s+", " ", BULLETS.sub(" ", text)).strip().strip("\"'“”‘’…. ").lower()


def _request(state: GraphState) -> str:
    """Teacher's prompt plus the change they asked for, so feedback can also change the topics."""
    feedback = state.get("teacher_feedback")
    return state["teacher_prompt"] + (f"\nRequested change (overrides the above): {feedback}" if feedback else "")


def _clos(bp: ExamBlueprint) -> str:
    return "; ".join(f"{i.clo}/{i.plo or '-'}" + (f" (default topic: {i.topic_hint})" if i.topic_hint else "")
                     for i in bp.clo_distribution)


def _ask_queries(system: str, human: str, fallback: list[str]) -> list[str]:
    """One search query per CLO from the AI, or the fallback if it fails or returns the wrong number."""
    try:
        out: SearchQueries = _ask(SearchQueries, system, human)
        if len(out.queries) == len(fallback) and all(q.strip() for q in out.queries):
            return out.queries
        log.warning("Expected %d search queries, got %d; using the fallback.", len(fallback), len(out.queries))
    except Exception as e:
        log.warning("Search query generation failed, using the fallback: %s", _err(e))
    return fallback


def initial_queries(state: GraphState, bp: ExamBlueprint) -> list[str]:
    """Reads each CLO's topic from the teacher's prompt."""
    request = _request(state)
    pdfs = sorted({d["file_name"] for d in queries.list_pdf_documents(bp.course_code, bp.paper_type)})
    return _ask_queries(P.PLAN_SYSTEM, P.PLAN_HUMAN.format(teacher_prompt=request, clos=_clos(bp), pdfs=", ".join(pdfs)),
                        fallback=[f"{i.topic_hint or ''} {request}".strip() for i in bp.clo_distribution])


# 1. retrieve_node -----------------------------------------------------------
def retrieve_node(state: GraphState) -> dict[str, Any]:
    bp, s = _bp(state), get_settings()
    search = state.get("search_queries") or initial_queries(state, bp)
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
def real_quote(quote: str, content: str) -> str | None:
    """The quote if it is in the chunk, else the chunk's closest sentence, else None."""
    if len(_norm(quote)) >= MIN_QUOTE_CHARS and _norm(quote) in _norm(content):
        return quote
    lines = [s.split("\n") for s in re.split(r"(?<=[.!?])\s+", BULLETS.sub(" ", content))]
    # Also try each sentence without its first lines, because page headings have no full stop
    sentences = [s for ls in lines for i in range(len(ls)) if len(_norm(s := "\n".join(ls[i:]))) >= MIN_QUOTE_CHARS]
    score, best = max(((SequenceMatcher(None, _norm(quote), _norm(s)).ratio(), s) for s in sentences), default=(0.0, ""))
    return re.sub(r"\s+", " ", best).strip() if score >= MIN_QUOTE_MATCH else None


def reader_node(state: GraphState) -> dict[str, Any]:
    chunks = state["retrieved_chunks"]
    listing = "\n\n".join(f"[chunk {n} | {c['clo']}]\n{c['content']}" for n, c in enumerate(chunks, 1))
    try:
        out: ReaderOutput = _ask(ReaderOutput, P.READER_SYSTEM, P.READER_HUMAN.format(
            paper_type=state["paper_type"], teacher_prompt=_request(state), chunks=listing))
    except Exception as e:  # All 3 providers failed -> let harness route to retry
        log.warning("Reader failed: %s", _err(e))
        return {"extracted_facts": [], "harness_errors": [f"Reader failed: {_err(e)}"]}
    facts: list[dict[str, Any]] = []
    for f in out.facts:
        if not 1 <= f.chunk_id <= len(chunks):
            continue
        c = chunks[f.chunk_id - 1]
        if quote := real_quote(f.exact_quote, c["content"]):  # Facts without real evidence are dropped
            facts.append({"clo": c["clo"], "kind": f.kind, "content": f.content, "exact_quote": quote,
                          "source_pdf": c["source_pdf"], "page_number": c["page_number"]})
    return {"extracted_facts": facts}


# 3. writer_node (Agent 2) ---------------------------------------------------
def build_paper(draft: DraftPaper, bp: ExamBlueprint, facts: list[dict[str, Any]]) -> GeneratedPaper:
    """Adds marks, CLO, PLO and evidence in code, so the AI cannot get them wrong. Skips subparts with a bad fact_id."""
    written = {d.subpart_id: d for d in draft.subparts if 1 <= d.fact_id <= len(facts)}
    blocks: dict[str, list[SubpartItem]] = {number: [] for number in bp.question_totals()}
    for spec in sorted(bp.subparts(), key=lambda s: s.subpart_id):
        if d := written.get(spec.subpart_id):
            fact = facts[d.fact_id - 1]
            blocks[spec.question_number].append(SubpartItem(
                subpart_id=spec.subpart_id, clo=spec.clo, plo=spec.plo, marks=spec.marks,
                question_text=d.question_text, rubric=d.rubric, source_pdf=fact["source_pdf"],
                page_number=fact["page_number"], exact_quote=fact["exact_quote"]))
    return GeneratedPaper(paper_type=bp.paper_type, total_marks=bp.total_marks, questions=[
        QuestionBlock(question_number=number, total_marks=bp.question_totals()[number], subparts=subparts)
        for number, subparts in blocks.items() if subparts])


def writer_node(state: GraphState) -> dict[str, Any]:
    facts = state.get("extracted_facts") or []
    if not facts:
        return {"draft_paper": None}
    bp = _bp(state)
    subparts = "\n".join(f"{x.subpart_id}|{x.marks}|{x.clo}|{x.plo or 'null'}" for x in bp.subparts())
    fact_lines = "\n".join(f"{n}. [{f['clo']}|{f['kind']}] {f['content']} || quote: \"{f['exact_quote']}\""
                           for n, f in enumerate(facts, 1))
    notes = [*(state.get("harness_errors") or [])]
    if state.get("teacher_feedback"):
        notes.append(f"Teacher feedback on previous variant: {state['teacher_feedback']}")
    corrections = ("\nFix these issues:\n- " + "\n- ".join(notes)) if notes else ""
    try:
        draft: DraftPaper = _ask(DraftPaper, P.WRITER_SYSTEM.format(paper_type=bp.paper_type), P.WRITER_HUMAN.format(
            teacher_prompt=state["teacher_prompt"], subparts=subparts, facts=fact_lines, corrections=corrections))
        return {"draft_paper": build_paper(draft, bp, facts).model_dump()}
    except Exception as e:
        log.warning("Writer failed: %s", _err(e))
        return {"draft_paper": None, "harness_errors": [f"Writer failed: {_err(e)}"]}


# 4. harness_node (Agent 3) --------------------------------------------------
def python_checks(paper: GeneratedPaper, bp: ExamBlueprint, chunks: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    got = {sp.subpart_id: sp for q in paper.questions for sp in q.subparts}
    for spec in bp.subparts():
        sp = got.get(spec.subpart_id)
        if sp is None:
            errors.append(f"{spec.subpart_id}: missing, or its fact_id is not in the list.")
            continue
        if sum(r.marks for r in sp.rubric) != sp.marks:
            errors.append(f"{spec.subpart_id}: rubric marks sum to {sum(r.marks for r in sp.rubric)}, not {sp.marks}.")
        if not any(_norm(sp.exact_quote) in _norm(c["content"]) for c in chunks
                   if c["page_number"] == sp.page_number and c["source_pdf"] == sp.source_pdf):
            errors.append(f"{spec.subpart_id}: exact_quote not found verbatim in {sp.source_pdf} p.{sp.page_number}.")
    return errors


def harness_node(state: GraphState) -> dict[str, Any]:
    if not state.get("draft_paper"):
        return {"harness_passed": False,
                "harness_errors": state.get("harness_errors") or ["Writer produced no paper (no verified facts)."]}
    bp, paper = _bp(state), GeneratedPaper.model_validate(state["draft_paper"])

    errors = python_checks(paper, bp, state["retrieved_chunks"])  # 0 tokens
    if errors:
        return {"harness_passed": False, "harness_errors": errors}

    qs = "\n".join(f"{sp.subpart_id} [{sp.clo}/{sp.plo or '-'}] {sp.question_text} | Evidence: \"{sp.exact_quote}\""
                   for q in paper.questions for sp in q.subparts)
    material = "\n\n".join(f"[{c['source_pdf']} | p.{c['page_number']}]\n{c['content']}" for c in state["retrieved_chunks"])
    try:
        verdict: HarnessVerdict = _ask(HarnessVerdict, P.HARNESS_SYSTEM,
                                       P.HARNESS_HUMAN.format(teacher_prompt=_request(state), paper_type=bp.paper_type,
                                                              clos=_clos(bp), material=material, questions=qs))
    except Exception as e:
        return {"harness_passed": False, "harness_errors": [f"Semantic check failed: {_err(e)}"]}
    if not verdict.passed:
        return {"harness_passed": False, "harness_errors": verdict.issues or ["Semantic check failed."]}
    return {"harness_passed": True, "harness_errors": []}


# 5. rewrite_query_node ------------------------------------------------------
def rewrite_query_node(state: GraphState) -> dict[str, Any]:
    bp = _bp(state)
    previous = state["search_queries"]  # Always set by retrieve_node
    new = _ask_queries(P.REWRITE_SYSTEM, P.REWRITE_HUMAN.format(
        teacher_prompt=_request(state), clos=_clos(bp), queries=json.dumps(previous),
        errors="; ".join((state.get("harness_errors") or [])[:8])), fallback=previous)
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
