"""Gemini embeddings with a free local backup (FastEmbed) for rate limits and outages.

The two models produce vectors that cannot be compared. Every chunk therefore stores a local vector, plus a
Gemini vector when Gemini was available, and each search uses one model only.
"""
import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastembed import TextEmbedding

from app.core.llm_factory import get_embeddings
from app.db import queries

log = logging.getLogger(__name__)
EmbeddingModel = Literal["gemini", "local"]
Vectors = list[list[float]]

LOCAL_MODEL = "BAAI/bge-small-en-v1.5"  # 384-dim, must match document_chunks.embedding_local
CACHE_DIR = Path(__file__).resolve().parents[2] / ".models"


@lru_cache
def _local_model() -> TextEmbedding:
    return TextEmbedding(LOCAL_MODEL, cache_dir=str(CACHE_DIR), threads=4)


def embed_local(texts: list[str]) -> Vectors:
    return [v.tolist() for v in _local_model().embed(texts)]


def embed_chunks(texts: list[str]) -> tuple[Vectors | None, Vectors | None]:
    """Returns (gemini, local) vectors. One may be None if that model failed; raises only if both failed."""
    local: Vectors | None = None
    try:
        local = embed_local(texts)
    except Exception as e:
        log.warning("Local embedding failed: %s: %s", type(e).__name__, str(e)[:200])
    try:
        return get_embeddings().embed_documents(texts), local
    except Exception as e:
        if local is None:
            raise
        log.warning("Gemini embedding failed, using the local model: %s", str(e)[:200])
        return None, local


def embed_queries(texts: list[str], course_code: str, paper_type: str) -> tuple[EmbeddingModel, Vectors]:
    """Embeds search queries with a model that covers every chunk of this course."""
    if queries.all_chunks_have("embedding", course_code, paper_type):
        try:
            return "gemini", get_embeddings().embed_documents(texts, task_type="RETRIEVAL_QUERY")
        except Exception as e:
            if not queries.all_chunks_have("embedding_local", course_code, paper_type):
                raise
            log.warning("Gemini query embedding failed, using the local model: %s", str(e)[:200])
    return "local", [v.tolist() for v in _local_model().query_embed(texts)]
