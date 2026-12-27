# Multiagent AI Examination System

## 1. Problem Statement

Teacher ke 1–10 PDFs se **Theory + Lab** papers aur Rubrics banate waqt 3 main maslay aate hain:

* **Hallucination:** AI PDFs ke bahar se definitions ya examples add kar deta hai.
* **Context Drift:** Zyada data hone se AI context bhool jata hai ya Theory aur Lab topics mix kar deta hai.
* **Blueprint Mismatch:** AI CLO/PLO aur marks distribution ke rules tod deta hai.

## 2. Solution: Closed-Domain Corrective RAG & Agent Harness

System **Sequential** (ek waqt mein Theory ya Lab) aur **Role-Based Isolation** par chalega:

* **Reader Agent:** Sirf retrieved PDF chunks aur prompt se verified facts, lab steps, aur page numbers nikalta hai.
* **Writer Agent:** Sirf Reader ka clean data aur CLO/PLO Blueprint use karke paper aur rubrics likhta hai.
* **Harness / Guardrail Agent:**
  * **Code Check:** Marks total, rubric sub-marks, aur exact PDF quotes verify karta hai.
  * **Semantic Check:** Confirm karta hai ke sawal assigned CLO/PLO test karta hai aur bahar ka data nahi hai.
* **3-Retry Loop:** Error par max 3 baar query refine karke database se dobara search karta hai; phir bhi na mile toh `"Data not found in PDFs"` bol kar ruk jata hai.

## 3. Database & Vector Search (Supabase)

* **Vector Storage (`pgvector`):** PDFs ke chunks, embeddings, aur metadata (`pdf_name`, `page_number`, `Theory`/`Lab` tag) store honge.
* **Similarity Search:** Prompt ke mutabiq sirf relevant chunks retrieve honge.
* **Blueprint & Variant State:** CLO/PLO structure aur `used_chunk_ids` save rahenge, taake On-Demand Variants (`1`, `2`, `3`) repeat na hon aur teacher HITL (Approve/Reject) kar sake.

## 4. Verified Tech Stack (No MCP)

* **Frontend:** Next.js (HTML/CSS) — PDFs upload, blueprint/prompt input, aur HITL review ke liye.
* **Backend:** Python + FastAPI + LangChain + LangGraph (7-node workflow + `interrupt()`).
* **Free LLM Fallback:** LangChain `.with_fallbacks()` ke zariye **Google AI Studio (Gemini)** → **Groq** → **OpenRouter (`:free`)**; rate limit par auto-switch aur saved state se resume.