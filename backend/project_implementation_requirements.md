# Project Implementation Requirements
**AI Exam Paper Generator** | Hybrid RAG (`pgvector` + FTS RRF), LangGraph Multi-Agent Workflow, FastAPI & Next.js

---

## 1. Retrieval Algorithm — Hybrid Search (`pgvector` + Full-Text RRF) + Per-CLO Retrieval

* **Supabase Hybrid Search (0 Extra LLM Tokens):** Ek hi SQL RPC function mein Vector Cosine Similarity (`pgvector` HNSW) aur Keyword Search (`tsvector` + GIN) dono chala kar Reciprocal Rank Fusion (RRF) se rank merge karein (Supabase Docs & Roshis.dev pattern).
* **Per-CLO Blueprint Retrieval:** Generic prompt par ek search ke bajaye har CLO ke topic par alag hybrid search chalayein (with `paper_type` filter aur `used_chunk_ids` exclusion).
* **Conditional Multi-Query (Sirf Failure Par):** Har baar Multi-RAG chalane ke bajaye sirf tab `rewrite_query_node` chalayein jab Harness Agent validation fail kare (max 3 tries).

---

## 2. Agents & LangGraph Nodes (Purpose Breakdown)

### 2.1 Three Core Agents (Role-Based Isolation)

* **Agent 1 — Reader / Extractor Agent:** Sirf retrieved chunks aur query dekhta hai; unmein se verified definitions, formulas, lab steps, aur exact `pdf_name` + `page_number` nikalta hai.
* **Agent 2 — Writer / Compliance Agent:** Sirf Reader ka clean data + CLO/PLO Blueprint + Teacher Feedback use karke Theory ya Lab paper aur Rubrics JSON format mein likhta hai.
* **Agent 3 — Harness / Guardrail Agent (Hybrid):**
  * **Python Code Check (0 tokens):** Total marks == blueprint marks? Rubric sub-marks match? Quoted source snippet PDF chunk mein exist karta hai?
  * **LLM Check:** Har sawal assigned CLO/PLO ko test karta hai aur koi outside-PDF content toh add nahi hua?

### 2.2 Seven LangGraph Nodes & Three Conditional Edges

* **`retrieve_node`:** Supabase RPC (`hybrid_match_chunks`) call karta hai (`Theory`/`Lab` filter + `used_chunk_ids` exclude).
* **`reader_node`:** Agent 1 ko run karta hai.
* **`writer_node`:** Agent 2 ko run karta hai.
* **`harness_node`:** Agent 3 (Python + LLM) se paper verify karta hai.
* **`rewrite_query_node`:** Error ya empty chunks par search query refine karta hai aur `retry_count += 1` karta hai.
* **`refusal_node`:** 3 retries ke baad bhi data na mile toh return karta hai: `"Data not found in uploaded PDFs."`
* **`hitl_review_node`:** LangGraph `interrupt()` se execution pause karta hai taake teacher approve/reject kar sake.

> **Conditional Edge Routing Rules (Exception & Retry Handling)**
> * **Edge 1 (after `retrieve_node`):** Chunks mile → `reader_node` | 0 chunks & `retry_count < 3` → `rewrite_query_node` | `retry_count == 3` → `refusal_node`.
> * **Edge 2 (after `harness_node`):** PASS → `hitl_review_node` | FAIL & `retry_count < 3` → `rewrite_query_node` | `retry_count == 3` → `refusal_node`.
> * **Edge 3 (after `hitl_review_node`):** `approve` → `END` | `reject` / `next_variant` → `retrieve_node` (with updated `used_chunk_ids` + `teacher_feedback`).

---

## 3. Supabase Implementation (4 Tables + 1 RPC + Checkpointer)

Supabase mein `vector` extension enable karein. Embeddings ke liye `gemini-embedding-001` (`output_dimensionality=768`) lock karein.

### SQL — Core Database Schema (Tables & Indexes)

```sql
CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Uploaded PDFs Registry
CREATE TABLE IF NOT EXISTS pdf_documents (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    course_code TEXT        NOT NULL,
    file_name   TEXT        NOT NULL,
    paper_type  TEXT        NOT NULL CHECK (paper_type IN ('Theory', 'Lab')),
    total_pages INT,
    created_at  TIMESTAMPTZ DEFAULT now()
);

-- 2. PDF Chunks + 768-dim Gemini Vector + Full-Text Search (Hybrid RAG)
CREATE TABLE IF NOT EXISTS document_chunks (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID        REFERENCES pdf_documents(id) ON DELETE CASCADE,
    course_code TEXT        NOT NULL,
    paper_type  TEXT        NOT NULL CHECK (paper_type IN ('Theory', 'Lab')),
    page_number INT         NOT NULL,
    content     TEXT        NOT NULL,
    embedding   VECTOR(768) NOT NULL,
    fts         TSVECTOR    GENERATED ALWAYS AS (to_tsvector('english', content)) STORED
);

CREATE INDEX IF NOT EXISTS idx_chunks_hnsw ON document_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_chunks_fts  ON document_chunks USING gin (fts);

-- 3. University CLO/PLO Blueprints
CREATE TABLE IF NOT EXISTS course_blueprints (
    id               UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    course_code      TEXT        NOT NULL,
    paper_type       TEXT        NOT NULL CHECK (paper_type IN ('Theory', 'Lab')),
    total_marks      INT         NOT NULL,
    clo_distribution JSONB       NOT NULL, -- e.g. [{"clo": "CLO-1", "plo": "PLO-1", "marks": 15}]
    created_at       TIMESTAMPTZ DEFAULT now()
);

-- 4. Generated Variants & HITL Tracking
CREATE TABLE IF NOT EXISTS generated_papers (
    id               UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id        TEXT        UNIQUE NOT NULL,
    blueprint_id     UUID        REFERENCES course_blueprints(id),
    variant_number   INT         DEFAULT 1,
    status           TEXT        NOT NULL CHECK (status IN ('pending_review', 'approved', 'rejected', 'refused')),
    paper_json       JSONB,
    used_chunk_ids   UUID[]      DEFAULT '{}',
    teacher_feedback TEXT,
    created_at       TIMESTAMPTZ DEFAULT now()
);
```

### 3.1 Supabase Integration Components

* **Supabase Storage (Optional):** Raw PDFs backup karne ke liye.
* **Supabase Postgres (`pgvector` + `fts`):** Hybrid Search RPC (`hybrid_match_chunks` using RRF) jo `paper_type` aur `NOT (id = ANY(excluded_ids))` filter kare.
* **LangGraph `PostgresSaver`:** Supabase ke Postgres connection string par LangGraph ka checkpointer chalega taake `interrupt()` ke baad server restart par bhi `thread_id` resume ho sake.

---

## 4. FastAPI Endpoints & Request/Response Flow

* **`POST /api/v1/upload-pdfs`:**
  * **Input:** `course_code`, `paper_type` (`Theory` | `Lab`), `files: list[UploadFile]` (1–10 PDFs).
  * **Action:** `pypdf`/`pymupdf` page-by-page extract → `RecursiveCharacterTextSplitter` (size 800, overlap 150) → batch embed via `gemini-embedding-001` (768-dim) → Supabase insert.
* **`POST /api/v1/blueprints`:**
  * **Input:** JSON (`course_code`, `paper_type`, `total_marks`, `clo_distribution`).
  * **Action:** `course_blueprints` table mein save karke `blueprint_id` return karta hai.
* **`POST /api/v1/generate`:**
  * **Input:** `{"blueprint_id": "...", "teacher_prompt": "...", "thread_id": "optional"}`.
  * **Action:** LangGraph run karta hai (`PostgresSaver` ke sath). `hitl_review_node` par `interrupt()` hota hai aur FastAPI `status: "pending_review"` + `paper_json` + `thread_id` return karta hai.
* **`POST /api/v1/review`:**
  * **Input:** `{"thread_id": "...", "decision": "approve" | "reject", "feedback": "..."}`.
  * **Action:** `graph.invoke(Command(resume={"decision": ..., "feedback": ...}), config={"configurable": {"thread_id": ...}})`. Reject par `used_chunk_ids` aur `feedback` ke sath naya variant banata hai.

---

## 5. Boilerplate Code (Ready for Claude Code)

### `app/core/llm_factory.py` (Gemini + Groq + OpenRouter Fallback & Gemini Embeddings)

```python
import os
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langchain_groq         import ChatGroq
from langchain_openai       import ChatOpenAI


def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    # Requires langchain-google-genai >= 4.2.4 for proper batching
    return GoogleGenerativeAIEmbeddings(
        model="gemini-embedding-001",
        output_dimensionality=768,
        google_api_key=os.environ["GOOGLE_API_KEY"],
    )


def get_llm_with_fallbacks(temperature: float = 0.0):
    gemini = ChatGoogleGenerativeAI(
        model="gemini-2.5-flash",
        temperature=temperature,
        google_api_key=os.environ["GOOGLE_API_KEY"],
    )
    groq = ChatGroq(
        model="openai/gpt-oss-120b",  # Current free-tier Groq model
        temperature=temperature,
        api_key=os.environ["GROQ_API_KEY"],
    )
    openrouter = ChatOpenAI(
        model="openrouter/free",
        base_url="https://openrouter.ai/api/v1",
        api_key=os.environ["OPENROUTER_API_KEY"],
        temperature=temperature,
    )
    return gemini.with_fallbacks([groq, openrouter])
```

### `app/graph/state.py` (LangGraph `GraphState`)

```python
from typing import TypedDict, Literal, List, Dict, Any, Optional


class GraphState(TypedDict):
    course_code:      str
    paper_type:       Literal["Theory", "Lab"]
    teacher_prompt:   str
    blueprint:        Dict[str, Any]             # CLO/PLO & marks rules
    search_queries:   List[str]                  # Per-CLO queries
    retrieved_chunks: List[Dict[str, Any]]
    used_chunk_ids:   List[str]                  # Prevents repeating questions across variants
    extracted_facts:  List[Dict[str, Any]]       # Output of Agent 1 (Reader)
    draft_paper:      Optional[Dict[str, Any]]   # Output of Agent 2 (Writer)
    harness_passed:   bool
    harness_errors:   List[str]
    retry_count:      int                        # Max 3
    variant_number:   int                        # 1, 2, 3
    teacher_decision: Optional[Literal["approve", "reject"]]
    teacher_feedback: Optional[str]
    final_status:     str
```

### `app/graph/workflow.py` (7 Nodes + 3 Conditional Edges + HITL `interrupt()`)

```python
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command
from app.graph.state import GraphState


def hitl_review_node(state: GraphState):
    decision_payload = interrupt({
        "paper":          state["draft_paper"],
        "variant_number": state["variant_number"],
        "status":         "pending_review",
    })
    return {
        "teacher_decision": decision_payload.get("decision"),
        "teacher_feedback": decision_payload.get("feedback", ""),
        "variant_number":   state["variant_number"] + (1 if decision_payload.get("decision") == "reject" else 0),
        "retry_count":      0,  # Reset retries for new variant
    }


def route_after_retrieve(state: GraphState):
    if state["retrieved_chunks"]:
        return "reader_node"
    return "rewrite_query_node" if state["retry_count"] < 3 else "refusal_node"


def route_after_harness(state: GraphState):
    if state["harness_passed"]:
        return "hitl_review_node"
    return "rewrite_query_node" if state["retry_count"] < 3 else "refusal_node"


def route_after_hitl(state: GraphState):
    return END if state["teacher_decision"] == "approve" else "retrieve_node"


def build_graph(checkpointer):
    builder = StateGraph(GraphState)

    # Register 7 nodes
    builder.add_node("retrieve_node",      retrieve_node)
    builder.add_node("reader_node",        reader_node)
    builder.add_node("writer_node",        writer_node)
    builder.add_node("harness_node",       harness_node)
    builder.add_node("rewrite_query_node", rewrite_query_node)
    builder.add_node("refusal_node",       refusal_node)
    builder.add_node("hitl_review_node",   hitl_review_node)

    builder.add_edge(START, "retrieve_node")
    builder.add_conditional_edges("retrieve_node", route_after_retrieve)
    builder.add_edge("reader_node", "writer_node")
    builder.add_edge("writer_node", "harness_node")
    builder.add_conditional_edges("harness_node", route_after_harness)
    builder.add_edge("rewrite_query_node", "retrieve_node")
    builder.add_conditional_edges("hitl_review_node", route_after_hitl)
    builder.add_edge("refusal_node", END)

    return builder.compile(checkpointer=checkpointer)
```

---

## 6. Backend ↔ Frontend Connection Pipeline

### 6.1 FastAPI CORS Configuration (`backend/app/main.py`)

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

### 6.2 Next.js API Client (`frontend/.env.local` & `frontend/src/lib/api.ts`)

* **Upload PDFs:** `POST ${API_URL}/api/v1/upload-pdfs` (`multipart/form-data`)
* **Save Blueprint:** `POST ${API_URL}/api/v1/blueprints` (`application/json`)
* **Start Generation:** `POST ${API_URL}/api/v1/generate` → returns `{ thread_id, status: "pending_review", paper_json }`
* **Submit HITL Decision:** `POST ${API_URL}/api/v1/review` → sends `{ thread_id, decision: "approve" | "reject", feedback }`

---

## 7. Manual Supabase Setup, Hybrid Search RPC & Verification

### 7.1 Step A: Create Project & Grab 3 Credentials

1. **Supabase Dashboard:** Go to **New Project → Project Settings → API**.
2. **API Keys:** Copy `SUPABASE_URL` (Project URL) and `SUPABASE_KEY` (`service_role` secret key — `backend/.env` only, never `frontend/`).
3. **Postgres URI:** Click **Connect** (top bar) → **URI** (Session pooler or Direct connection) → paste into `DATABASE_URL` in `backend/.env`.

### 7.2 Step B: Hybrid Search RPC (Supabase SQL Editor)

```sql
CREATE OR REPLACE FUNCTION hybrid_match_chunks(
    query_text        TEXT,
    query_embedding   VECTOR(768),
    match_course_code TEXT,
    match_paper_type  TEXT,
    excluded_ids      UUID[] DEFAULT '{}',
    match_count       INT    DEFAULT 8,
    rrf_k             INT    DEFAULT 60
)
RETURNS TABLE (
    id          UUID,
    document_id UUID,
    page_number INT,
    content     TEXT,
    rrf_score   FLOAT
)
LANGUAGE sql
AS $$
WITH semantic AS (
    SELECT dc.id,
           ROW_NUMBER() OVER (ORDER BY dc.embedding <=> query_embedding) AS rank_ix
    FROM document_chunks dc
    WHERE dc.course_code = match_course_code
      AND dc.paper_type  = match_paper_type
      AND NOT (dc.id = ANY(excluded_ids))
    ORDER BY dc.embedding <=> query_embedding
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
```

### 7.3 Step C: Purpose of Each Table in Supabase

| Table Name | Role | Key Purpose |
| :--- | :--- | :--- |
| `pdf_documents` | File Registry | Tracks uploaded PDFs (`file_name`, `course_code`, `paper_type`, `total_pages`); deleting a row cascades to its chunks. |
| `document_chunks` | Hybrid RAG Store | Stores text chunks, `page_number`, 768-dim Gemini embedding, and generated `fts` vector queried by `hybrid_match_chunks`. |
| `course_blueprints` | CLO/PLO Rules | Holds exam structure (`total_marks`, `paper_type`, `clo_distribution`) for per-CLO retrieval and harness validation. |
| `generated_papers` | HITL & Variants | Persists generated drafts, `variant_number`, `status`, `teacher_feedback`, and `used_chunk_ids` to avoid repeating questions. |
| `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` | LangGraph State | Auto-created by `checkpointer.setup()` so `interrupt()` pauses at `hitl_review_node` and resumes by `thread_id`. |

---

## 8. Exception Handling & Structural Validation Notes

> **CRITICAL EXCEPTIONS CAUGHT IN REFERENCE BLUEPRINT JSON**
> 1. **Theory `total_marks` vs. `clo_distribution` sum mismatch:**
>    * Declared `total_marks = 50`, but `11 + 7 + 11 + 16 = 45` (5 marks unaccounted for).
>    * `CLO-1` (`a:4`, `b:3`, `c:4`) and `CLO-2` (`a:3`, `b:4`) lack `Q1`/`Q2` prefixes, unlike `CLO-3` (`Q3a:3`, `Q4a:8`) and `CLO-4` (`Q4b:8`, `Q4c:8`).
> 2. **Lab `Q3` subpart conflict:**
>    * `questions` lists 2 subparts (`["a:8", "b:11"]` = 19 marks), whereas `clo_distribution` lists 3 (`Q3a:3`, `Q3b:8`, `Q3c:8` = 19 marks).
>    * Deterministic Harness validation requires one canonical source of truth.

### 8.1 Aligned Pydantic Schemas (`backend/app/graph/schemas.py`)

```python
from typing import List, Literal, Optional
from pydantic import BaseModel


# --- Blueprint Input Schemas (Saved in Supabase course_blueprints) ---

class CLODistributionItem(BaseModel):
    clo:                str                   # e.g., "CLO-1"
    plo:                Optional[str] = None  # None for Theory, "PLO-1" for Lab
    marks:              int
    question_structure: List[str]             # e.g., ["Q1a:4", "Q1b:3", "Q1c:4"]
    topic_hint:         Optional[str] = None  # Keyword anchor for Per-CLO search


class ExamBlueprint(BaseModel):
    paper_type:       Literal["Theory", "Lab"]
    total_marks:      int
    clo_distribution: List[CLODistributionItem]


# --- Writer Agent Output Schemas (Generated Exam + Rubrics) ---

class RubricCriterion(BaseModel):
    criterion: str
    marks:     int


class SubpartItem(BaseModel):
    subpart_id:    str                        # Must match blueprint, e.g., "Q2a"
    clo:           str                        # e.g., "CLO-2"
    plo:           Optional[str] = None       # e.g., "PLO-2" or None
    marks:         int
    question_text: str
    rubric:        List[RubricCriterion]      # Sum must equal subpart marks
    source_pdf:    str
    page_number:   int
    exact_quote:   str                        # Verified by Harness Python check


class QuestionBlock(BaseModel):
    question_number: str                      # e.g., "Q1", "Q2"
    total_marks:     int
    subparts:        List[SubpartItem]


class GeneratedPaper(BaseModel):
    paper_type:  Literal["Theory", "Lab"]
    total_marks: int
    questions:   List[QuestionBlock]
```

### 8.2 Zero-Token Python Checks in `harness_node`

1. **Grand Total Check:** `sum(q.total_marks for q in paper.questions) == blueprint.total_marks`
2. **Subpart-to-Blueprint Match:** Every `Q1a:4` entry in `blueprint.clo_distribution` exists in `paper.questions` with matching `subpart_id`, `marks`, `clo`, and `plo`.
3. **Rubric Math Check:** For every subpart, `sum(r.marks for r in subpart.rubric) == subpart.marks`
4. **Quote Grounding Check:** Normalized `subpart.exact_quote` appears in the retrieved `document_chunks` for that `page_number`.