-- The HNSW index is searched across all courses and filtered afterwards, so a course could get fewer chunks than
-- requested as the table grows. Iterative scan keeps searching until enough matching chunks are found.
ALTER FUNCTION hybrid_match_chunks(TEXT, VECTOR, TEXT, TEXT, UUID[], INT, INT) SET hnsw.iterative_scan = 'strict_order';
ALTER FUNCTION hybrid_match_chunks_local(TEXT, VECTOR, TEXT, TEXT, UUID[], INT, INT) SET hnsw.iterative_scan = 'strict_order';
