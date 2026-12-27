"""PDF -> page text -> chunks -> batch embeddings (Gemini + local backup) -> Supabase."""
from io import BytesIO

from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from app.core.config import get_settings
from app.core.embeddings import embed_chunks
from app.db import queries
from app.graph.schemas import PaperType, UploadedPdf


def _splitter() -> RecursiveCharacterTextSplitter:
    s = get_settings()
    return RecursiveCharacterTextSplitter(chunk_size=s.chunk_size, chunk_overlap=s.chunk_overlap)


def extract_page_chunks(data: bytes) -> tuple[int, list[tuple[int, str]]]:
    """Returns (total_pages, [(page_number, chunk_text), ...]) with 1-based page numbers."""
    reader = PdfReader(BytesIO(data))
    splitter = _splitter()
    chunks: list[tuple[int, str]] = []
    for page_no, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        chunks.extend((page_no, c) for c in splitter.split_text(text) if c.strip())
    return len(reader.pages), chunks


def process_pdf(course_code: str, paper_type: PaperType, file_name: str, data: bytes) -> UploadedPdf:
    total_pages, page_chunks = extract_page_chunks(data)
    if not page_chunks:
        raise ValueError(f"No extractable text in '{file_name}' (scanned PDFs need OCR first).")

    gemini, local = embed_chunks([text for _, text in page_chunks])
    document_id = queries.insert_pdf_document(course_code, file_name, paper_type, total_pages)
    try:
        rows = [
            {
                "document_id": document_id,
                "course_code": course_code,
                "paper_type": paper_type,
                "page_number": page_no,
                "content": text,
                "embedding": gemini[i] if gemini else None,
                "embedding_local": local[i] if local else None,
            }
            for i, (page_no, text) in enumerate(page_chunks)
        ]
        queries.insert_chunks(rows)
    except Exception:
        queries.delete_pdf_document(document_id)  # Cascade removes partial chunks
        raise
    return UploadedPdf(document_id=document_id, file_name=file_name, total_pages=total_pages, chunks=len(rows),
                       embedding_model="gemini" if gemini else "local")
