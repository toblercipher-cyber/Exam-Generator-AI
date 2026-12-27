# Technical Requirements

## 1. Agents Kitne Banenge? (3 Core Agents)

* **Agent 1 — Reader / Extractor Agent:**
  * Sirf retrieved PDF chunks aur teacher ka prompt dekhta hai.
  * Raw chunks mein se verified facts, formulas, lab steps, aur exact `pdf_name` + `page_number` nikalta hai.
* **Agent 2 — Writer / Compliance Agent:**
  * Agent 1 ka clean data + CLO/PLO Blueprint use karke Theory ya Lab paper aur rubrics likhta hai.
* **Agent 3 — Harness / Guardrail Agent (Hybrid):**
  * **Python Check (0 tokens):** Marks ka total, rubric sub-marks, aur PDF quote matching check karta hai.
  * **LLM Check:** Confirm karta hai ke sawal assigned CLO/PLO ko test karta hai aur bahar ka koi topic add nahi hua.

## 2. LangGraph Nodes Kitne Honge? (7 Nodes)

1. **`retrieve_node`:** Database (`pgvector`) se relevant chunks nikalna (`Theory`/`Lab` filter + pehle se `used_chunk_ids` exclude karke).
2. **`reader_node`:** Agent 1 ko chalana (verified points extract karne ke liye).
3. **`writer_node`:** Agent 2 ko chalana (CLO/PLO format mein paper + rubrics likhne ke liye).
4. **`harness_node`:** Agent 3 ko chalana (marks, quotes, aur CLO validation ke liye).
5. **`rewrite_query_node`:** Agar context kam ya ghalat ho, toh search query ko refine karna aur `retry_count + 1` karna.
6. **`refusal_node`:** 3 tries ke baad bhi material na mile toh safely return karna: `"Is topic ka material uploaded PDFs mein maujood nahi hai."`
7. **`hitl_review_node`:** LangGraph `interrupt()` yahan pause karega taake teacher Next.js UI par paper Approve ya Reject (with feedback) kar sake.

> **Direct Flow:** `START` → `retrieve_node` | `reader_node` → `writer_node` | `writer_node` → `harness_node` | `rewrite_query_node` → `retrieve_node` | `refusal_node` → `END`.

## 3. Conditional Edges Kitne Required Hain? (3 Conditional Edges)

* **Edge 1 (after `retrieve_node`):**
  * Chunks mil gaye → `reader_node`
  * 0 chunks mile & `retry_count < 3` → `rewrite_query_node`
  * 0 chunks mile & `retry_count == 3` → `refusal_node`
* **Edge 2 (after `harness_node`):**
  * Validation PASS → `hitl_review_node`
  * Validation FAIL & `retry_count < 3` → `rewrite_query_node`
  * Validation FAIL & `retry_count == 3` → `refusal_node`
* **Edge 3 (after `hitl_review_node` — Teacher ke decision par):**
  * **Approve** → `END` (paper & `used_chunk_ids` lock)
  * **Reject / Next Variant** → wapas `retrieve_node` (teacher ke feedback + updated `used_chunk_ids` ke sath Variant 2 ya 3 banane ke liye)

## 4. Fallbacks Kitne Lagayein? (2 Levels)

### Level 1 — LLM API Fallback Chain (4 Layers via LangChain `.with_fallbacks()`)

* **Primary:** Google AI Studio (Gemini Flash — free tier)
* **Fallback 1:** Groq (Llama 3.3 70B — free tier, super fast)
* **Fallback 2:** OpenRouter (`:free` model)
* **Fallback 3:** Local Ollama (0 cost, jab saari cloud APIs rate-limit ho jayein)

### Level 2 — RAG Retry Fallback

* Maximum **3 iterations** (`retry_count: 0 → 3`). Agar 3 baar query rewrite aur database search ke baad bhi valid data na mile, toh `refusal_node` par safe exit.