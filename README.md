# AI Exam Paper Generator

Upload course PDFs, define an exam format (marks, CLOs, PLOs), and get a Theory or Lab paper with grading rubrics. Every question is based on the uploaded PDFs, and a teacher approves the paper or asks for changes.

**Stack:** Next.js, FastAPI, LangGraph, Supabase (Postgres + pgvector), and Gemini with Groq and OpenRouter as backups.

## How it works

```text
PDFs -> retrieve -> Reader -> Writer -> Harness -> teacher review -> approved
           ^                              |              |
           |------- rewrite query <-------|              |
           |------------------ changes requested <-------|
```

- **Reader** pulls facts and exact quotes from the PDF text.
- **Writer** writes the questions and rubrics from those facts.
- **Harness** checks the paper. If it fails, the search queries are rewritten and it tries again, up to 3 times.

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
