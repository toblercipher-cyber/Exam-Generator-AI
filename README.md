# AI Exam Paper Generator

Upload course PDFs, set an exam format, and get a Theory or Lab paper with a marking guide. Every question comes from your PDFs, and the teacher makes the final decision.

## The problem

Making an exam paper by hand takes time. Each paper must match the right marks, CLOs (course goals) and PLOs (degree goals). A normal AI chatbot is faster, but it:

- **Makes things up:** it adds facts that are not in the course PDFs.
- **Mixes topics:** it forgets content or mixes Theory with Lab.
- **Breaks the format:** the marks, CLOs and PLOs come out wrong.

## Our solution

Three AI agents work as a team:

| Agent | Job |
|---|---|
| **Reader** | Picks out facts and exact quotes from the PDFs |
| **Writer** | Writes questions and marking guides from those facts |
| **Harness** | Checks marks, quotes and topics before the teacher sees the paper |

If the PDFs do not cover a topic, the system is designed to refuse instead of guessing.

## Contributions

Hannan worked on the project architecture and requirements. Faizan and Arham worked on the technical implementation.

### Syed Abdul Hannan: architecture and requirements

- Gathered the requirements for the exam generator
- Chose the technologies, including LangChain and LangGraph
- Designed the agents, the Agent Harness and the API structure
- Planned the workflow, and how many nodes it needs
- Designed the backup plan for AI models and embeddings
- Defined the Supabase requirements, and worked on the database and queries
- Set up GitHub and handled product deployment

### Faizan Ahmed: agents, workflow and testing

- Worked on the Agent Harness architecture
- Built the Reader, Writer and Harness agents
- Coded the 7 workflow nodes
- Built the RAG system (finding PDF text and giving it to the AI)
- Worked on Pydantic data checks and the FastAPI backend
- Tested the project from start to end, including unit tests, agent-to-agent tests, and runs with sets of 10 and 13 PDFs

### Abdul Arham: database, search and frontend

- Built the Supabase database, tables and queries
- Loaded the UIT-format data and its embeddings into the database
- Built hybrid search (search by meaning + search by keyword)
- Built the embedding backup (Google embeddings, then a local FastEmbed model)
- Built the frontend
- Built the 5 helper tools listed below

## How it works

```text
PDFs -> retrieve -> Reader -> Writer -> Harness -> teacher review -> approved
           ^                              |              |
           |------- rewrite query <-------|              |
           |------------------ changes requested <-------|
```

**7 nodes** (steps in the workflow):

| Node | What it does |
|---|---|
| `retrieve_node` | Finds matching text in the PDFs |
| `reader_node` | Runs the Reader agent |
| `writer_node` | Runs the Writer agent |
| `harness_node` | Runs the Harness agent |
| `rewrite_query_node` | Improves the search words and tries again, up to 3 times |
| `refusal_node` | Stops if the topic is not found |
| `hitl_review_node` | Waits for the teacher to approve or ask for changes |

**5 helper tools** (functions the nodes use; the AI does not choose them itself):

| Tool | What it does |
|---|---|
| `hybrid_match_chunks` | Searches the PDFs by meaning and keyword |
| `initial_queries` | Turns the teacher's message into one search per CLO |
| `real_quote` | Removes facts that have no real quote in the PDF |
| `build_paper` | Adds marks, CLOs, PLOs and page numbers by code |
| `python_checks` | Finds wrong marks, missing questions and false quotes |

## Technologies

| Part | Used |
|---|---|
| Frontend | Next.js, React, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI, Pydantic |
| Agents | LangGraph, LangChain |
| Database | Supabase (PostgreSQL + pgvector) |
| AI models | Gemini, with Groq and OpenRouter as backups |
| Embeddings | Google Gemini, with FastEmbed as a local backup |

## Quick start (already set up)

Open two PowerShell terminals in the project folder.

**Terminal 1: backend**

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000
```

**Terminal 2: frontend**

```powershell
npm.cmd --prefix frontend run dev
```

Then open <http://localhost:3000/app>. API docs are at <http://localhost:8000/docs>.

Press `Ctrl + C` in each terminal to stop.

## First-time setup

Run all commands from the project folder, in this order.

### 1. Install the requirements

- Python 3.13 (the version this project is run with)
- Node.js 20.9 or newer
- A [Supabase](https://supabase.com) project
- API keys for [Google Gemini](https://aistudio.google.com), [Groq](https://console.groq.com) and [OpenRouter](https://openrouter.ai). All three are required.

### 2. Install the backend packages

```powershell
py -3.13 -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 3. Install the frontend packages

```powershell
npm.cmd --prefix frontend install
```

### 4. Add the environment files

Create `backend/.env`:

```env
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-supabase-secret-key
DATABASE_URL=postgresql://user:password@host:5432/postgres
GOOGLE_API_KEY=your-gemini-key
GROQ_API_KEY=your-groq-key
OPENROUTER_API_KEY=your-openrouter-key
```

- `SUPABASE_KEY` is the **secret** (`service_role`) key, not the public one.
- `DATABASE_URL` is under **Connect** in the Supabase dashboard. Use the Session pooler or Direct connection.

Create `frontend/.env.local`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
```

Never commit these files or put the secret key in the frontend.

### 5. Create the database

In the Supabase **SQL Editor**, run these in order:

1. The table schema: the SQL block in section 3 of [project_implementation_requirements.md](backend/project_implementation_requirements.md).
2. The `hybrid_match_chunks` function: the SQL block in section 7.2 of the same file.
3. [001_local_embeddings.sql](backend/app/db/migrations/001_local_embeddings.sql)
4. [002_full_filtered_search.sql](backend/app/db/migrations/002_full_filtered_search.sql)
5. Row Level Security, so the public key cannot read or change the data:

```sql
ALTER TABLE pdf_documents     ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_chunks   ENABLE ROW LEVEL SECURITY;
ALTER TABLE course_blueprints ENABLE ROW LEVEL SECURITY;
ALTER TABLE generated_papers  ENABLE ROW LEVEL SECURITY;
```

The backend creates the LangGraph checkpoint tables when it first starts. Once it has, protect those too:

```sql
ALTER TABLE checkpoints           ENABLE ROW LEVEL SECURITY;
ALTER TABLE checkpoint_blobs      ENABLE ROW LEVEL SECURITY;
ALTER TABLE checkpoint_writes     ENABLE ROW LEVEL SECURITY;
ALTER TABLE checkpoint_migrations ENABLE ROW LEVEL SECURITY;
```

### 6. Add sample exam formats (optional)

Adds one Theory (`CS-301`) and one Lab (`CS-301L`) format:

```powershell
.\.venv\Scripts\python.exe backend\app\scripts\seed_blueprints.py
```

### 7. Run the project

Use the two commands in [Quick start](#quick-start-already-set-up).

## Using the app

1. Upload 1 to 10 PDFs for a course. Samples are in `test-pdfs/`.
2. Choose or create an exam format with the same course code and paper type.
3. Name the topic for each CLO and the difficulty, like `CLO-1: normalization, CLO-2: joins, medium`, and generate the paper.
4. Approve the paper, or type what should change to get a new version.
5. Print an approved paper or save it as a PDF.

Only text is read from PDFs. Scanned pages and text inside images are skipped.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Can't reach the backend` | Start the backend and check that it uses port 8000. |
| Port 8000 or 3000 is already in use | The app may already be running in another terminal. Stop it there with `Ctrl + C`. |
| Browser shows a CORS error | Open the app at `http://localhost:3000`. Other ports are not allowed by default. |
| `Missing required environment variables` | Fill in the named values in `backend/.env`, then restart the backend. |
| `ModuleNotFoundError` | Repeat step 2 of the setup. |
| `Data not found in uploaded PDFs.` | Upload PDFs that cover the CLO topics, and check that the course code and paper type match. |

## Project structure

```text
backend/app/api/        REST endpoints
backend/app/core/       settings, AI models, embeddings, Supabase client
backend/app/db/         database queries and migrations
backend/app/graph/      LangGraph workflow, agents and prompts
backend/app/scripts/    one-time setup scripts
backend/app/services/   PDF processing
frontend/src/           Next.js app
test-pdfs/              sample PDFs and test guides
```

More detail: [BACKEND_GUIDE.md](BACKEND_GUIDE.md) and [SUPABASE_GUIDE.md](SUPABASE_GUIDE.md) (Roman Urdu).

## Before putting it online

The app has no login. Anyone who can reach the backend can see and use every course, so add authentication before deploying it publicly.
