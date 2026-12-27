# Supabase Guide

Supabase hamara online database hai. PDFs ka text, embeddings, exam formats aur papers sab yahin save hote hain.
Yeh guide 27 December 2026 ko asli database dekh kar likhi gayi hai.

## 1. Kaam kaise chalta hai

```text
PDF --> chunks --> embeddings --> Supabase mein save
                                      |
Teacher ka topic --> embedding --> RPC search --> 4 behtareen chunks --> AI --> paper
```

Is tareeqe ko **RAG** kehte hain: pehle apni PDFs se dhoondo, phir AI se likhwao. Is se AI apni taraf se baatein kam banata hai.

---

## 2. Tables

### Hamari 4 tables

**`pdf_documents`**: har PDF ki ek row
- Kya hai: `file_name`, `course_code`, `paper_type`, `total_pages`.
- Asli PDF file save nahi hoti, sirf us ki maloomat aur text.

**`document_chunks`**: sab se aham table, har chunk ki ek row

| Column | Kya hai |
|---|---|
| `document_id` | Yeh chunk kis PDF ka hai |
| `course_code`, `paper_type` | Taake search sirf isi course mein ho |
| `page_number` | Kis page se aaya |
| `content` | Asli text |
| `embedding` | Gemini ke 768 numbers |
| `embedding_local` | Free local model ke 384 numbers |
| `fts` | Keyword search ke liye text. Supabase isay khud banata hai |

**`course_blueprints`**: exam ke formats
- Kya hai: course, type, `total_marks` aur `clo_distribution` (CLOs, topics aur questions ki list).

**`generated_papers`**: bane hue papers
- Kya hai: `paper_json` (poora paper), `status`, `variant_number`, `teacher_feedback`, `used_chunk_ids`.
- Naya version purane ki jagah le leta hai, kyun ke ek `thread_id` ki sirf ek row hoti hai.

### LangGraph ki 4 tables

`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`

- LangGraph inhein khud banata aur chalata hai. In mein graph ki state save hoti hai.
- Isi wajah se teacher baad mein bhi paper approve kar sakta hai, chahe backend restart ho jaye.
- In mein haath se kuch na badlein.

### Tables ka aapas mein taalluq

- Ek PDF ke bohat se chunks hote hain. **PDF delete karo to us ke chunks bhi khud delete ho jate hain.**
- Har paper ek format se jura hota hai. Jis format ka paper ban chuka ho, woh delete nahi hota.

---

## 3. Hybrid search: do tareeqe ek sath

| | Semantic (similarity) search | Keyword search |
|---|---|---|
| Kya dekhta hai | Text ka **matlab** | Asli **alfaaz** |
| Kaise | Embeddings ka faasla: jitna kam, matlab utna qareeb | Alfaaz ka milna (`fts` column) |
| Kis mein acha | "data ki hifazat" se "security" bhi mil jaye | `AFTER UPDATE`, `BCNF` jaise khaas naam |
| Kamzori | Khaas naam choot sakte hain | Alag alfaaz mein likhi baat nahi milti |

**Semantic aur similarity search yahan ek hi cheez hain:** matlab ka milna similarity se naapa jata hai.

**Hybrid kyun?** Ek ki kamzori doosra poori karta hai.

---

## 4. RRF: do lists ko ek banana

RRF (Reciprocal Rank Fusion) dono searches ke natije milata hai. Yeh score nahi, balke **position** dekhta hai:

```text
score = 1 / (60 + position)      phir dono searches ke scores jama
```

| Chunk | Semantic mein | Keyword mein | Kul score |
|---|---|---|---|
| A | 1st | 3rd | 0.0164 + 0.0159 = **0.0323** |
| B | 2nd | nahi mila | **0.0161** |

Chunk A jeet gaya, kyun ke dono searches ne usay pasand kiya.

**Position kyun?** Dono searches ke scores alag paimane ke hote hain, is liye seedha jama nahi ho sakte. Position dono mein ek jaisi cheez hai.

---

## 5. RPC: database ke andar function

RPC koi AI model nahi hai. Yeh Supabase mein save kiya hua **function** hai, jisay Python naam se bulata hai.

| Function | Kab chalta hai |
|---|---|
| `hybrid_match_chunks` | Jab Gemini ki embedding ho |
| `hybrid_match_chunks_local` | Jab local model ki embedding ho |

**Yeh kya karta hai:**
1. Sirf sahi course aur paper type ke chunks leta hai.
2. Pehle istemal ho chuke chunks (`excluded_ids`) chhor deta hai.
3. Dono searches chalata hai aur RRF se milata hai.
4. Behtareen chunks wapas deta hai (hamari app 4 maangti hai).

**Faida:** sab kaam database mein hota hai. Sab chunks laptop par nahi aate, sirf 4 aate hain. Is liye search tez hai.

---

## 6. Indexes: search tez karne ke liye

Index kitaab ke aakhir wali fehrist ki tarah hai: poori kitaab parhe baghair cheez mil jati hai.

- **HNSW** (2 indexes): embeddings mein tez search. Ek Gemini ke liye, ek local ke liye.
- **GIN**: keyword search ke liye.

---

## 7. RLS: data ki hifazat

RLS (Row Level Security) tay karta hai ke kaun si row kaun dekh sakta hai.

- **Sab 8 tables par RLS ON hai, aur koi policy (ijazat) nahi bani.** Matlab public key se koi row na parhi ja sakti hai na likhi ja sakti hai.
- Hamara backend **secret key** use karta hai, jis par RLS lagu nahi hota. Is liye app chalti hai.

```text
Browser --> hamara backend --secret key--> Supabase   (chalta hai)
Koi aur --------------------public key---> Supabase   (kuch nahi milta)
```

**Yaad rakhein:**
- Secret key sirf `backend/.env` mein rahe. Frontend ya GitHub par kabhi na dalein.
- RLS teachers ko ek doosre se alag **nahi** karta. App mein login nahi hai, is liye jo bhi backend tak pohanch jaye, sab courses dekh sakta hai. Internet par dalne se pehle login zaroori hai.

---

## 8. Kya hamara RAG multimodal hai?

**Nahi.** Multimodal RAG text ke sath tasveerein aur diagrams bhi samajhta hai. Hamari app sirf **text** parhti hai, is liye PDF ki tasveer ke andar likha text choot jata hai.

Hamare paas yeh cheezein hain:

| Naam | Hamari app mein |
|---|---|
| Hybrid RAG | Haan: matlab + keyword search |
| Do embedding models | Haan: Gemini, aur backup mein local |
| Har CLO ki alag search | Haan |
| Multimodal (tasveerein) | Nahi |

---

## 9. Ek kami jo test mein mili

App search mein topic ke sath teacher ka poora prompt bhi jor deti hai. Keyword search tab hi natija deti hai jab **sab** alfaaz ek hi chunk mein hon. Is liye prompt jurte hi keyword search khali ho jati hai:

| Topic | Sirf topic | Topic + prompt |
|---|---|---|
| trigger | 10 chunks | 0 |
| deadlock prevention | 5 chunks | 0 |
| correlated subquery | 2 chunks | 0 |

Test wala prompt: `Make a hard, scenario-based lab exam.`

**Matlab:** aise waqt sirf semantic search kaam karti hai, hybrid ka poora faida nahi milta.
**Hal:** search sirf CLO ke topic se ho. Teacher ka prompt AI ko paper likhte waqt phir bhi milega.
