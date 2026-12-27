"""REST API: upload PDFs, save blueprints, generate papers, HITL review."""
import logging
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from pydantic import ValidationError

from app.core.config import get_settings
from app.db import queries
from app.graph.schemas import (
    BlueprintResponse, ExamBlueprint, GenerateRequest, PaperStatusResponse, PaperType, ReviewRequest,
    UploadedPdf, UploadResponse,
)
from app.graph.state import GraphState
from app.services.pdf_processor import process_pdf

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")


def _graph(request: Request) -> CompiledStateGraph:
    return request.app.state.graph


def _config(thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}}


def _run(graph: CompiledStateGraph, payload: Any, thread_id: str) -> None:
    try:
        graph.invoke(payload, _config(thread_id))
    except Exception as e:
        log.exception("Graph run failed for thread %s", thread_id)
        raise HTTPException(502, f"Generation failed ({type(e).__name__}). Retry later.") from e


def _respond(graph: CompiledStateGraph, thread_id: str) -> PaperStatusResponse:
    snap = graph.get_state(_config(thread_id))
    v: GraphState = snap.values
    if "hitl_review_node" in snap.next:
        status, message = "pending_review", None
    elif v.get("final_status") == "refused":
        status, message = "refused", v.get("final_message")
    else:
        status, message = "approved", None
    paper = v.get("draft_paper") if status != "refused" else None
    queries.upsert_generated_paper({
        "thread_id": thread_id, "blueprint_id": v["blueprint_id"], "variant_number": v.get("variant_number", 1),
        "status": status, "paper_json": paper, "used_chunk_ids": v.get("used_chunk_ids") or [],
        "teacher_feedback": v.get("teacher_feedback"),
    })
    return PaperStatusResponse(thread_id=thread_id, status=status, variant_number=v.get("variant_number", 1),
                               paper_json=paper, message=message)


@router.post("/upload-pdfs", response_model=UploadResponse)
def upload_pdfs(
    course_code: Annotated[str, Form(min_length=1)],
    paper_type: Annotated[PaperType, Form()],
    files: Annotated[list[UploadFile], File()],
) -> UploadResponse:
    limit = get_settings().max_pdfs_per_upload
    if not 1 <= len(files) <= limit:
        raise HTTPException(422, f"Upload between 1 and {limit} PDFs.")
    bad = [f.filename for f in files if not (f.filename or "").lower().endswith(".pdf")]
    if bad:
        raise HTTPException(422, f"Only PDF files are accepted: {bad}")

    docs: list[UploadedPdf] = []
    for f in files:
        name = f.filename or "upload.pdf"
        try:
            docs.append(process_pdf(course_code, paper_type, name, f.file.read()))
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        except Exception as e:
            log.exception("Processing failed for %s", name)
            raise HTTPException(502, f"Failed to process '{name}' ({type(e).__name__}).") from e
    return UploadResponse(course_code=course_code, paper_type=paper_type, documents=docs)


@router.post("/blueprints", response_model=BlueprintResponse)
def create_blueprint(blueprint: ExamBlueprint) -> BlueprintResponse:
    row = queries.insert_blueprint(blueprint.model_dump(mode="json"))
    return BlueprintResponse(blueprint_id=row["id"])


@router.get("/blueprints")
def list_blueprints() -> list[dict[str, Any]]:
    return queries.list_blueprints()


@router.get("/documents")
def list_documents(course_code: str, paper_type: PaperType) -> list[dict[str, Any]]:
    return queries.list_pdf_documents(course_code, paper_type)


@router.post("/generate", response_model=PaperStatusResponse)
def generate(req: GenerateRequest, request: Request) -> PaperStatusResponse:
    row = queries.get_blueprint(req.blueprint_id)
    if not row:
        raise HTTPException(404, "Blueprint not found.")
    try:
        bp = ExamBlueprint.model_validate(row)
    except ValidationError as e:
        raise HTTPException(422, f"Stored blueprint is inconsistent: {e.errors()[0]['msg']}") from e

    graph, thread_id = _graph(request), req.thread_id or str(uuid4())
    if graph.get_state(_config(thread_id)).values:
        raise HTTPException(409, "thread_id already exists; use /review to continue it.")

    initial: GraphState = {
        "blueprint_id": req.blueprint_id, "course_code": bp.course_code, "paper_type": bp.paper_type,
        "teacher_prompt": req.teacher_prompt, "blueprint": bp.model_dump(mode="json"), "search_queries": [],
        "retrieved_chunks": [], "used_chunk_ids": queries.get_used_chunk_ids(req.blueprint_id),
        "extracted_facts": [], "draft_paper": None, "harness_passed": False, "harness_errors": [],
        "retry_count": 0, "variant_number": 1, "teacher_decision": None, "teacher_feedback": None,
        "final_status": "pending_review", "final_message": None,
    }
    _run(graph, initial, thread_id)
    return _respond(graph, thread_id)


@router.post("/review", response_model=PaperStatusResponse)
def review(req: ReviewRequest, request: Request) -> PaperStatusResponse:
    graph = _graph(request)
    if "hitl_review_node" not in graph.get_state(_config(req.thread_id)).next:
        raise HTTPException(409, "This thread is not awaiting review.")
    _run(graph, Command(resume={"decision": req.decision, "feedback": req.feedback}), req.thread_id)
    return _respond(graph, req.thread_id)
