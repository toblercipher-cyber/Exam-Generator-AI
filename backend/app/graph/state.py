"""LangGraph state shared by all 7 nodes."""
from typing import Any, Literal, TypedDict


class GraphState(TypedDict, total=False):
    blueprint_id: str
    course_code: str
    paper_type: Literal["Theory", "Lab"]
    teacher_prompt: str
    blueprint: dict[str, Any]              # ExamBlueprint.model_dump()
    search_queries: list[str]              # One per CLO, same order as clo_distribution
    retrieved_chunks: list[dict[str, Any]]  # id, clo, source_pdf, page_number, content
    used_chunk_ids: list[str]              # Excluded from retrieval (variant de-duplication)
    extracted_facts: list[dict[str, Any]]  # Agent 1 output
    draft_paper: dict[str, Any] | None     # Agent 2 output (GeneratedPaper)
    harness_passed: bool
    harness_errors: list[str]
    retry_count: int                       # Max settings.max_retries
    variant_number: int
    teacher_decision: Literal["approve", "reject"] | None
    teacher_feedback: str | None
    final_status: str                      # pending_review | approved | refused
    final_message: str | None
