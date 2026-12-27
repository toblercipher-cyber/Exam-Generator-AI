"""Thin Supabase helpers for the 4 tables and the hybrid_match_chunks RPC."""
from typing import Any

from app.core.supabase_client import get_supabase

INSERT_BATCH = 100


# --- course_blueprints ---
def insert_blueprint(row: dict[str, Any]) -> dict[str, Any]:
    return get_supabase().table("course_blueprints").insert(row).execute().data[0]


def get_blueprint(blueprint_id: str) -> dict[str, Any] | None:
    res = get_supabase().table("course_blueprints").select("*").eq("id", blueprint_id).limit(1).execute()
    return res.data[0] if res.data else None


def list_blueprints() -> list[dict[str, Any]]:
    return get_supabase().table("course_blueprints").select("*").order("created_at").execute().data


# --- pdf_documents / document_chunks ---
def list_pdf_documents(course_code: str, paper_type: str) -> list[dict[str, Any]]:
    return (
        get_supabase().table("pdf_documents").select("id,file_name,total_pages")
        .eq("course_code", course_code).eq("paper_type", paper_type).order("created_at").execute().data
    )


def insert_pdf_document(course_code: str, file_name: str, paper_type: str, total_pages: int) -> str:
    row = {"course_code": course_code, "file_name": file_name, "paper_type": paper_type, "total_pages": total_pages}
    return get_supabase().table("pdf_documents").insert(row).execute().data[0]["id"]


def delete_pdf_document(document_id: str) -> None:
    get_supabase().table("pdf_documents").delete().eq("id", document_id).execute()


def insert_chunks(rows: list[dict[str, Any]]) -> int:
    sb = get_supabase()
    for i in range(0, len(rows), INSERT_BATCH):
        sb.table("document_chunks").insert(rows[i : i + INSERT_BATCH]).execute()
    return len(rows)


def get_document_names(document_ids: list[str]) -> dict[str, str]:
    if not document_ids:
        return {}
    res = get_supabase().table("pdf_documents").select("id,file_name").in_("id", document_ids).execute()
    return {r["id"]: r["file_name"] for r in res.data}


def all_chunks_have(column: str, course_code: str, paper_type: str) -> bool:
    res = (
        get_supabase().table("document_chunks").select("id").eq("course_code", course_code)
        .eq("paper_type", paper_type).is_(column, "null").limit(1).execute()
    )
    return not res.data


def hybrid_match_chunks(
    query_text: str,
    query_embedding: list[float],
    course_code: str,
    paper_type: str,
    excluded_ids: list[str],
    match_count: int,
    model: str = "gemini",
) -> list[dict[str, Any]]:
    params = {
        "query_text": query_text,
        "query_embedding": query_embedding,
        "match_course_code": course_code,
        "match_paper_type": paper_type,
        "excluded_ids": excluded_ids,
        "match_count": match_count,
    }
    function = "hybrid_match_chunks" if model == "gemini" else "hybrid_match_chunks_local"
    return get_supabase().rpc(function, params).execute().data or []


# --- generated_papers ---
def upsert_generated_paper(row: dict[str, Any]) -> None:
    get_supabase().table("generated_papers").upsert(row, on_conflict="thread_id").execute()


def get_generated_paper(thread_id: str) -> dict[str, Any] | None:
    res = get_supabase().table("generated_papers").select("*").eq("thread_id", thread_id).limit(1).execute()
    return res.data[0] if res.data else None


def get_used_chunk_ids(blueprint_id: str) -> list[str]:
    """Chunk IDs locked by approved variants of this blueprint (so new variants never repeat)."""
    res = (
        get_supabase().table("generated_papers").select("used_chunk_ids")
        .eq("blueprint_id", blueprint_id).eq("status", "approved").execute()
    )
    return sorted({cid for r in res.data for cid in (r.get("used_chunk_ids") or [])})
