# Backend Guide (LangChain + LangGraph)

Is file mein sirf woh backend samjhaya gaya hai jo AI ka kaam karta hai. FastAPI is mein shamil nahi hai.

## Pehle poori kahani

1. Teacher PDF deta hai. App us ka text chhote tukron (chunks) mein kaat kar Supabase mein save karti hai.
2. Teacher paper maangta hai. App us ke prompt se har CLO ka topic nikal kar PDFs mein search karti hai.
3. **Reader** agent un tukron se facts nikalta hai.
4. **Writer** agent un facts se paper likhta hai.
5. **Harness** paper check karta hai. Ghalti ho to dobara koshish hoti hai.
6. Teacher paper ko approve karta hai ya changes maangta hai.

**Chand alfaaz:**

| Lafz | Matlab |
|---|---|
| Chunk | PDF ke text ka chhota tukra (800 characters tak) |
| Embedding | Text ka matlab, numbers ki list ki shakal mein |
| Node | Graph ka ek step, yani ek function |
| Edge | Ek step se agle step ka raasta |
| Blueprint | Exam format: CLOs, questions aur marks |

---

## 1. `graph/schemas.py`: data ka naqsha

Yeh file batati hai ke data kis shakal mein hona chahiye. Agar data ghalat ho to Pydantic error de deta hai, is liye ghalat data aage nahi jata.

### Exam format wali classes

**`SubpartSpec`**
- Ek question part ki maloomat rakhti hai, jaise Q1a.
- Attributes: `subpart_id` (Q1a), `question_number` (Q1), `marks`, `clo`, `plo`.

**`CLODistributionItem`**
- Format ki ek CLO row hai.
- Attributes: `clo`, `plo`, `marks`, `question_structure` (jaise `["Q1a:4", "Q1b:3"]`) aur `topic_hint` (sirf purane formats mein; tab kaam aata hai jab prompt mein topic na ho).
- **`subparts()`** ka loop har `"Q1a:4"` ko `:` par torta hai, taake `Q1a` aur `4` alag ho jayen. Likhne ka tareeqa ghalat ho to error deta hai.

**`ExamBlueprint`**
- Poora exam format: `course_code`, `paper_type`, `total_marks`, `clo_distribution`.
- **`_consistent()`** ka loop har CLO check karta hai: marks ka jor sahi ho, koi part do dafa na ho, aur Lab mein PLO zaroor ho.
- **`subparts()`** sab CLOs ke parts ek list mein deta hai.
- **`question_totals()`** ka loop har question ke marks jorta hai, jaise Q1 = 4 + 3 = 7.

### AI ke jawab wali classes

| Class | Kis ka jawab | Is mein kya hai |
|---|---|---|
| `ExtractedFact` | Reader | Ek fact: `chunk_id`, `kind`, `content`, `exact_quote` |
| `ReaderOutput` | Reader | Sab facts ki list |
| `RubricCriterion` | Writer | Marking ka ek point aur us ke marks |
| `DraftSubpart` | Writer | Sirf `subpart_id`, `fact_id`, sawal aur marking guide |
| `DraftPaper` | Writer | Sab `DraftSubpart` ki list |
| `SubpartItem`, `QuestionBlock`, `GeneratedPaper` | Code khud banata hai | Poora paper: marks, CLO, PLO, PDF, page aur quote ke sath |
| `HarnessVerdict` | Harness | `passed` (haan ya na) aur `issues` (ghaltiyan) |
| `SearchQueries` | Pehli search aur query rewrite | Har CLO ki search line |

**Yeh kyun chahiye?** AI ko in classes ki shakal mein jawab dena parta hai. Is se humein saaf data milta hai, na ke lamba paragraph.

---

## 2. `graph/state.py`: graph ki yaad-dasht

`GraphState` ek shared copy ki tarah hai. Har node is mein se parhta hai aur apna natija is mein likh deta hai.

| State | Maqsad |
|---|---|
| `blueprint_id` | Kaun sa format istemal ho raha hai |
| `course_code`, `paper_type` | Sirf isi course aur type ki PDFs mein search ho |
| `teacher_prompt` | Teacher ne kya maanga |
| `blueprint` | Poora exam format |
| `search_queries` | Har CLO ki ek search line |
| `retrieved_chunks` | PDFs se mile hue tukre |
| `used_chunk_ids` | Pehle istemal ho chuke tukre, taake sawal repeat na hon |
| `extracted_facts` | Reader ka natija |
| `draft_paper` | Writer ka paper |
| `harness_passed` | Paper pass hua ya nahi |
| `harness_errors` | Kya ghaltiyan milin |
| `retry_count` | Kitni dafa dobara koshish hui (zyada se zyada 3) |
| `variant_number` | Paper ka version: 1, 2, 3... |
| `teacher_decision` | `approve` ya `reject` |
| `teacher_feedback` | Teacher ne kya changes maange |
| `final_status` | `pending_review`, `approved` ya `refused` |
| `final_message` | Aakhri message, jaise data na milne ka |

---

## 3. `db/queries.py`: Supabase se baat

Database ka lagbhag sara kaam is file mein hai. Baqi code ko table ki tafseel jaanne ki zaroorat nahi parti.

### Table `course_blueprints`

- **`insert_blueprint(row)`**: naya exam format save karta hai. `row` mein course code, type, total marks aur CLO list hoti hai. Supabase nayi row wapas deta hai jis mein us ki `id` hoti hai.
- **`get_blueprint(id)`**: ek format `id` se dhoondta hai. Na mile to `None` deta hai.
- **`list_blueprints()`**: sab formats deta hai, purane pehle.

### Tables `pdf_documents` aur `document_chunks`

- **`insert_pdf_document(...)`**: PDF ka naam, course, type aur pages save karta hai, aur us ki `id` deta hai. Yahi `id` us PDF ke har chunk ke sath lagti hai.
- **`insert_chunks(rows)`**: **embeddings yahan save hoti hain.** Har row mein text, page number, `embedding` (Gemini) aur `embedding_local` (free model) hote hain. Loop 100-100 rows bhejta hai, taake ek request bohat bari na ho.
- **`delete_pdf_document(id)`**: agar chunks save karte waqt error aaye to PDF ko mita deta hai. Us ke chunks bhi khud mit jate hain, is liye aadha data nahi bachta.
- **`list_pdf_documents(...)`**: ek course ki PDFs ki list deta hai.
- **`get_document_names(ids)`**: PDF ki `id` se us ka naam deta hai, taake paper mein source dikh sake.
- **`all_chunks_have(column, ...)`**: dekhta hai ke course ke har chunk mein yeh embedding mojood hai ya nahi. Is se faisla hota hai ke search kis model se ho.

### Search: `hybrid_match_chunks(...)`

- Yeh Supabase ke andar bana hua search function chalata hai.
- Do tareeqon se dhoondta hai: **matlab** se (embedding) aur **alfaaz** se (keywords). Phir dono natije mila kar behtareen chunks deta hai.
- `excluded_ids` wale chunks chhor deta hai, taake sawal repeat na hon.
- Gemini aur local model ke liye alag function chalta hai, kyun ke dono ke numbers aapas mein compare nahi ho sakte.

### Table `generated_papers`

- **`upsert_generated_paper(row)`**: paper save karta hai. Agar isi `thread_id` ka paper pehle se ho to usay update karta hai.
- **`get_used_chunk_ids(blueprint_id)`**: approved papers mein istemal hue chunks ki list deta hai. Loop sab papers ki ids jama karta hai aur double ids hata deta hai.
- **`get_generated_paper(thread_id)`**: ek paper dhoondta hai. Abhi app mein kahin istemal nahi ho raha.

---

## 4. `services/pdf_processor.py`: PDF se Supabase tak

- **`_splitter()`**: text kaatne wala tool banata hai. Har chunk 800 characters tak ka hota hai. Aas paas ke chunks mein 150 tak characters common ho sakte hain, taake baat beech se na kate.
- **`extract_page_chunks(data)`**: loop har page ka text nikal kar chunks banata hai. Har chunk ke sath page number rakhta hai, taake baad mein saboot diya ja sake.
- **`process_pdf(...)`**: poora kaam karta hai: text nikalo, embeddings banao, PDF save karo, phir chunks save karo. Agar PDF mein text na ho (scan ki hui) to error deta hai.

---

## 5. `core/llm_factory.py`: AI models aur API fallback

### Fallback kaise kaam karta hai

```text
Gemini  --fail-->  Groq  --fail-->  OpenRouter  --fail-->  error
```

App hamesha **Gemini** se shuru karti hai. Limit khatam ho, server band ho ya koi aur error aaye, to wahi sawal khud **Groq** ko jata hai, aur phir **OpenRouter** ko. Har naye sawal par dobara Gemini se shuru hota hai.

### Functions

- **`_chat_models()`**: teeno models isi tarteeb mein banata hai. `temperature=0` hai, taake jawab zyada seedha aur kam random ho.
- **`get_structured_llm(schema)`**: loop har model ko batata hai ke jawab kis class ki shakal mein dena hai. Phir `with_fallbacks()` teeno ko jorta hai. **Fallback asal mein yahan banta hai.**
- **`_time_limited(model, seconds)`**: OpenRouter kabhi kabhi atak jata hai. Yeh 90 seconds baad intezar khatam kar deta hai, taake app freeze na ho.
- **`get_embeddings()`**: Gemini ka embedding model deta hai (768 numbers).
- **`get_llm_with_fallbacks()`**: aam text ke liye fallback. Abhi app mein kahin istemal nahi ho raha.

**Yaad rahe:** test mein Groq aur OpenRouter Gemini ke baghair poora paper mukammal nahi kar sake thay. Yeh chhoti rukawat mein madad karte hain, Gemini ki poori jagah nahi lete.

---

## 6. `core/embeddings.py`: embedding model kaise badalta hai

| Model | Kahan chalta hai | Numbers | Limit |
|---|---|---|---|
| Gemini | Google ka server | 768 | Hai |
| `bge-small-en-v1.5` | Aap ka laptop | 384 | Nahi |

### PDF upload par: `embed_chunks(texts)`

1. Pehle local model se embeddings banti hain.
2. Phir Gemini se koshish hoti hai.
3. Gemini ki limit khatam ho to sirf local embeddings save hoti hain, aur upload phir bhi mukammal hota hai.
4. Error sirf tab aata hai jab **dono** fail hon.

### Search par: `embed_queries(texts, ...)`

1. Dekhta hai ke course ke har chunk mein Gemini embedding hai ya nahi.
2. Agar hai to Gemini se search karta hai.
3. Agar kisi chunk mein nahi hai, ya Gemini fail ho jaye, to local model se search karta hai.

**Dono ko mix kyun nahi karte?** Dono models ke numbers alag zabaanon ki tarah hain. Mix karne se search ghalat natije degi.

**Chhote functions:** `_local_model()` local model ko sirf ek dafa load karta hai. `embed_local()` us se embeddings banata hai.

### `core` ki baqi do files

- **`config.py`**: `.env` se keys leta hai, aur settings rakhta hai, jaise 3 retries aur har CLO ke 4 chunks. `require()` ka kaam hai ke key na ho to saaf error de.
- **`supabase_client.py`**: Supabase ka connection ek dafa banata hai aur phir wahi baar baar istemal karta hai.

---

## 7. `graph/nodes.py`: graph ke 7 steps

`graph/prompts.py` mein har agent ki hidayaat likhi hain. Nodes un hidayaat ke sath AI ko call karte hain.

### Madadgar functions

- **`_ask(schema, system, human)`**: AI se sawal poochta hai aur tay shuda shakal mein jawab leta hai.
- **`_llm(schema)`**: har schema ka AI model ek dafa bana kar yaad rakhta hai.
- **`_norm(text)`**: extra spaces aur quotes hata kar text chhote huroof mein karta hai, taake do texts asani se compare hon.
- **`_bp(state)`**: state se exam format nikalta hai. **`_err(e)`**: error ko chhota message banata hai.
- **`initial_queries()`**: AI teacher ke prompt (aur feedback) se har CLO ka topic nikal kar search line banata hai. AI fail ho to poora prompt hi search line ban jata hai.

### Node 1: `retrieve_node` (dhoondna)

- Loop har CLO ke liye alag search karta hai aur 4 tak chunks laata hai.
- Mile hue chunks ko `excluded` list mein dalta hai, taake do CLOs ko wahi chunk na mile.
- Agar kisi ek CLO ka bhi kuch na mile, to list khali bhejta hai aur error likhta hai.

### Node 2: `reader_node` (Agent 1, parhna)

- Sab chunks AI ko deta hai aur sirf kaam ke facts nikalwata hai.
- AI sirf chunk ka number aur quote deta hai. CLO, PDF ka naam aur page number code khud lagata hai.
- **`real_quote()`** har quote ko chunk se milata hai. Thori ghalat ho to us ki jagah chunk ka sab se milta julta asli jumla lagata hai. Bilkul na mile to fact hata deta hai.
- Teeno APIs fail hon to app crash nahi hoti. Error state mein likha jata hai aur dobara koshish hoti hai.

### Node 3: `writer_node` (Agent 2, likhna)

- Facts aur marks ki list de kar AI se sawal aur marking guide likhwata hai. Sawal mein poora data (relation, log, tables) likhna zaroori hai.
- **`build_paper()`** us mein marks, CLO, PLO, page aur quote code se lagata hai, taake AI in mein ghalti na kar sake.
- Loops questions ke parts aur facts ko saaf lines mein badalte hain, taake AI asani se samjhe.
- Pichli ghaltiyan aur teacher ka feedback bhi deta hai, taake agli dafa paper behtar ho.

### Node 4: `harness_node` (Agent 3, checking)

**Yeh sab se aham node hai.** AI ghalti kar sakta hai, is liye paper teacher tak jane se pehle do checks hote hain.

**Check 1: `python_checks()`** (sirf Python, koi AI token nahi)

| Kya check hota hai | Misaal |
|---|---|
| Har part mojood ho | Format mein Q2b hai to paper mein bhi ho |
| Marking guide ke marks | Jor us part ke marks ke barabar |
| Quote asli ho | Jumla waqai us PDF ke us page wale chunk mein ho |

Marks, CLO aur PLO check nahi karne parte, kyun ke woh `build_paper()` format se khud lagata hai.

**Check 2: AI check** (sirf tab jab Check 1 pass ho)
- Kya sawal waqai apne CLO ko test karta hai?
- Kya us ka tareeqa PDFs mein mojood hai? Sawal ka data (values, tables) naya ho sakta hai.
- Kya sawal mein solve karne ka poora data hai?

Marking guide ka jawab sahi hai ya nahi, yeh **check nahi hota**. Yeh teacher ko dekhna hai.

**Python pehle kyun?** Yeh muft, tez aur marks mein pakka hai. Agar paper yahin fail ho jaye to AI ke tokens bach jate hain. AI wala check 100% pakka nahi hota, is liye teacher ka review zaroori hai.

### Node 5: `rewrite_query_node` (behtar search)

- Kuch na mile ya paper fail ho, to AI se naye search alfaaz banwata hai.
- `retry_count` mein 1 jorta hai, taake koshish hamesha na chalti rahe.
- AI fail ho to purane alfaaz hi istemal karta hai.

### Node 6: `refusal_node` (mana karna)

- 3 retries ke baad bhi paper na bane to saaf mana karta hai: `Data not found in uploaded PDFs.`
- Ghalat paper dene se mana karna behtar hai.
- **Kami:** API fail hone par bhi yahi message aata hai, chahe topic PDF mein mojood ho.

### Node 7: `hitl_review_node` (teacher ka faisla)

- `interrupt()` graph ko yahan rok deta hai. State Supabase ke database mein save rehti hai, is liye backend restart ho to bhi kaam zaya nahi hota.
- **Approve:** paper final ho jata hai.
- **Reject:** version number barhta hai, `retry_count` 0 hota hai, aur feedback ke sath naya paper banta hai.
- `paper_chunk_ids()` dhoondta hai ke paper mein kaun se chunks quote hue, taake agle version mein woh dobara na aayen.

---

## 8. `graph/workflow.py`: poora graph

Yeh file sab nodes ko jorti hai aur tay karti hai ke kis ke baad kaun chalega.

```text
START
  |
  v
retrieve <-----------------------------+
  |                                    |
  |-- kuch na mila --> [retry baqi?] --+-- haan: rewrite_query --> retrieve
  |                         |
  |                         +-- nahi: refusal --> END
  v
reader --> writer --> harness
                        |
                        |-- fail --> [retry baqi?]  (upar wala hi raasta)
                        |
                        v pass
                   hitl_review (teacher)
                        |
                        |-- approve --> END
                        |-- reject ---> retrieve  (naya version)
```

### Seedhe raaste (normal edges)

Yeh hamesha ek hi taraf jate hain:
- START → retrieve
- reader → writer → harness
- rewrite_query → retrieve
- refusal → END

### Shart wale raaste (conditional edges)

Yahan ek chhota function state dekh kar agla step chunta hai.

| Function | Kab chalta hai | Faisla |
|---|---|---|
| `route_after_retrieve` | Search ke baad | Chunks mile → reader. Nahi mile → retry ya refusal |
| `route_after_harness` | Checking ke baad | Pass → teacher. Fail → retry ya refusal |
| `route_after_hitl` | Teacher ke baad | Approve → END. Reject → retrieve |

**`_retry_or_refuse()`** pehle do functions ki madad karta hai. `retry_count` 3 se kam ho to `rewrite_query_node`, warna `refusal_node`. Yani ek version ke liye 1 pehli koshish aur 3 retries, kul 4 koshishen.

### `build_graph(checkpointer)`

- Loop 7 nodes ko graph mein add karta hai, phir edges un ko jorte hain.
- `checkpointer` har step ke baad state ko database mein save karta hai.
- `compile()` graph ko chalne ke liye tayyar karta hai.

### Ek misaal

1. Teacher 30 marks ka paper maangta hai. `retrieve` chunks laata hai, `reader` facts nikalta hai, `writer` paper likhta hai.
2. `harness` dekhta hai ke total 28 hai. **Fail.** `retry_count` 1 ho jata hai.
3. Search dobara hoti hai, aur `writer` ko bataya jata hai ke total ghalat tha.
4. Naya paper 30 ka hai aur quotes asli hain. **Pass.** Paper teacher ke paas jata hai.
5. Teacher approve karta hai. Graph khatam.
