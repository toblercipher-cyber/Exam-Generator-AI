-- Backup embeddings (BAAI/bge-small-en-v1.5, 384-dim) for when Gemini is rate limited.
-- Gemini and local vectors live in separate columns: they are different vector spaces and must never be compared.
ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS embedding_local VECTOR(384);
ALTER TABLE document_chunks ALTER COLUMN embedding DROP NOT NULL;  -- NULL = Gemini was unavailable at upload
CREATE INDEX IF NOT EXISTS idx_chunks_local_hnsw ON document_chunks USING hnsw (embedding_local vector_cosine_ops);

-- Same as hybrid_match_chunks, but searches embedding_local
CREATE OR REPLACE FUNCTION hybrid_match_chunks_local(
    query_text        TEXT,
    query_embedding   VECTOR(384),
    match_course_code TEXT,
    match_paper_type  TEXT,
    excluded_ids      UUID[] DEFAULT '{}',
    match_count       INT    DEFAULT 8,
    rrf_k             INT    DEFAULT 60
)
RETURNS TABLE (id UUID, document_id UUID, page_number INT, content TEXT, rrf_score FLOAT)
LANGUAGE sql
AS $$
WITH semantic AS (
    SELECT dc.id, ROW_NUMBER() OVER (ORDER BY dc.embedding_local <=> query_embedding) AS rank_ix
    FROM document_chunks dc
    WHERE dc.course_code = match_course_code
      AND dc.paper_type  = match_paper_type
      AND dc.embedding_local IS NOT NULL
      AND NOT (dc.id = ANY(excluded_ids))
    ORDER BY dc.embedding_local <=> query_embedding
    LIMIT match_count * 2
),
keyword AS (
    SELECT dc.id,
           ROW_NUMBER() OVER (ORDER BY ts_rank_cd(dc.fts, websearch_to_tsquery('english', query_text)) DESC) AS rank_ix
    FROM document_chunks dc
    WHERE dc.course_code = match_course_code
      AND dc.paper_type  = match_paper_type
      AND NOT (dc.id = ANY(excluded_ids))
      AND dc.fts @@ websearch_to_tsquery('english', query_text)
    ORDER BY ts_rank_cd(dc.fts, websearch_to_tsquery('english', query_text)) DESC
    LIMIT match_count * 2
)
SELECT dc.id, dc.document_id, dc.page_number, dc.content,
       (COALESCE(1.0 / (rrf_k + semantic.rank_ix), 0.0) +
        COALESCE(1.0 / (rrf_k + keyword.rank_ix),  0.0))::FLOAT AS rrf_score
FROM document_chunks dc
LEFT JOIN semantic ON dc.id = semantic.id
LEFT JOIN keyword  ON dc.id = keyword.id
WHERE semantic.id IS NOT NULL OR keyword.id IS NOT NULL
ORDER BY rrf_score DESC
LIMIT match_count;
$$;

NOTIFY pgrst, 'reload schema';
