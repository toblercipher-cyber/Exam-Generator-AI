"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ChangeEvent, type FormEvent, type ReactNode } from "react";
import { BlueprintForm } from "@/components/BlueprintForm";
import { Icon } from "@/components/Icon";
import { PaperView } from "@/components/PaperView";
import {
  generatePaper, getBlueprints, getDocuments, reviewPaper, uploadPdfs,
  type Blueprint, type Paper, type PaperResult, type PaperStatus, type PdfDoc,
} from "@/lib/api";

interface Message {
  id: string;
  at?: number; // Missing on messages saved before times were recorded
  role: "user" | "assistant";
  text?: string;
  error?: boolean;
  paper?: Paper;
  threadId?: string;
  variant?: number;
  status?: PaperStatus | "replaced";
}
type Chats = Record<string, Message[]>;
interface Job { blueprintId: string; label: string; startedAt: number }

const STORE = "exam-chats-v1";
const newId = () => Math.random().toString(36).slice(2);

const time = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

function Entry({ role, at, children }: { role: Message["role"]; at?: number; children: ReactNode }) {
  return (
    <div className={`entry ${role}`}>
      <span className="avatar"><Icon name={role === "user" ? "user" : "file"} /></span>
      <div className="entry-body">
        <p className="entry-meta"><strong>{role === "user" ? "You" : "Exam Generator"}</strong>{at && <time dateTime={new Date(at).toISOString()}>{time.format(at)}</time>}</p>
        {children}
      </div>
    </div>
  );
}

function Working({ job }: { job: Job }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="msg working" role="status">
      <span className="pulse" aria-hidden="true" />{job.label}
      <span className="elapsed" aria-hidden="true">{Math.max(0, Math.round((now - job.startedAt) / 1000))}s</span>
    </div>
  );
}

export default function Home() {
  const [blueprints, setBlueprints] = useState<Blueprint[] | null>(null);
  const [selected, setSelected] = useState("");
  const [docs, setDocs] = useState<PdfDoc[] | null>(null);
  const [chats, setChats] = useState<Chats>({});
  const [loaded, setLoaded] = useState(false);
  const [draft, setDraft] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const [loadError, setLoadError] = useState("");
  const [creating, setCreating] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const end = useRef<HTMLDivElement>(null);

  const blueprint = blueprints?.find((b) => b.id === selected);
  const messages = chats[selected] ?? [];
  const pending = messages.findLast((m) => m.status === "pending_review");
  const busy = job !== null;

  const loadBlueprints = useCallback(async (select?: string) => {
    setLoadError("");
    try {
      const list = await getBlueprints();
      setBlueprints(list);
      setSelected((cur) => select ?? (cur || list[0]?.id || ""));
    } catch (e) {
      setLoadError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    try {
      setChats(JSON.parse(localStorage.getItem(STORE) ?? "{}"));
    } catch { /* unreadable history: start fresh */ }
    setLoaded(true);
    if (new URLSearchParams(location.search).has("new")) {
      setCreating(true);
      history.replaceState(null, "", location.pathname);
    }
    loadBlueprints();
  }, [loadBlueprints]);

  useEffect(() => {
    if (loaded) localStorage.setItem(STORE, JSON.stringify(chats));
  }, [chats, loaded]);

  useEffect(() => {
    if (!blueprint) return;
    let current = true;
    setDocs(null);
    getDocuments(blueprint).then((d) => current && setDocs(d), (e: Error) => current && setLoadError(e.message));
    return () => { current = false; };
  }, [blueprint]);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages.length, job, selected]);

  const add = (id: string, m: Omit<Message, "id">) =>
    setChats((c) => ({ ...c, [id]: [...(c[id] ?? []), { ...m, id: newId(), at: Date.now() }] }));
  const setStatus = (id: string, threadId: string, status: Message["status"]) =>
    setChats((c) => ({
      ...c,
      [id]: (c[id] ?? []).map((m) => (m.threadId === threadId && m.status === "pending_review" ? { ...m, status } : m)),
    }));

  async function run(id: string, label: string, task: () => Promise<void>) {
    setJob({ blueprintId: id, label, startedAt: Date.now() });
    try {
      await task();
    } catch (e) {
      add(id, { role: "assistant", error: true, text: (e as Error).message });
    } finally {
      setJob(null);
    }
  }

  function addResult(id: string, r: PaperResult) {
    if (r.status === "refused" || !r.paper_json) {
      add(id, {
        role: "assistant", error: true,
        text: "I couldn't write a paper that is fully backed by your PDFs. Upload material that covers every CLO, or name the topics more specifically, then ask again.",
      });
    } else {
      add(id, { role: "assistant", paper: r.paper_json, threadId: r.thread_id, variant: r.variant_number, status: r.status });
    }
  }

  function send(e?: FormEvent) {
    e?.preventDefault();
    const text = draft.trim();
    if (!text || busy || !blueprint || !docs?.length) return;
    setDraft("");
    add(selected, { role: "user", text });
    const id = selected;
    if (pending?.threadId) {
      const thread = pending.threadId;
      run(id, "Writing a new version", async () => {
        const r = await reviewPaper(thread, "reject", text);
        setStatus(id, thread, "replaced");
        addResult(id, r);
      });
    } else {
      run(id, "Reading your PDFs and writing the paper", async () => addResult(id, await generatePaper(id, text)));
    }
  }

  function approve(threadId: string) {
    const id = selected;
    run(id, "Saving your approval", async () => {
      await reviewPaper(threadId, "approve");
      setStatus(id, threadId, "approved");
    });
  }

  function upload(e: ChangeEvent<HTMLInputElement>) {
    const files = [...(e.target.files ?? [])];
    e.target.value = "";
    if (!files.length || !blueprint) return;
    const target = blueprint;
    add(target.id, { role: "user", text: `Uploaded ${files.map((f) => f.name).join(", ")}` });
    run(target.id, "Reading and indexing your PDFs", async () => {
      const r = await uploadPdfs(target, files);
      const pages = r.documents.reduce((n, d) => n + d.total_pages, 0);
      const backup = r.documents.some((d) => d.embedding_model === "local") ? " Google's search model wasn't available, so I used the backup model." : "";
      add(target.id, { role: "assistant", text: `Done. I read ${pages} ${pages === 1 ? "page" : "pages"}.${backup} Tell me what the paper should focus on.` });
      const fresh = await getDocuments(target);
      setSelected((cur) => { if (cur === target.id) setDocs(fresh); return cur; });
    });
  }

  function clearChat() {
    if (pending && !confirm("This paper isn't approved yet. Clear the chat and lose it?")) return;
    setChats((c) => ({ ...c, [selected]: [] }));
  }

  const placeholder = !blueprint ? "Choose an exam format first"
    : !docs ? "Loading your PDFs…"
    : !docs.length ? "Attach a course PDF to start"
    : pending ? "What should change in this paper?"
    : "What should the exam cover?";

  return (
    <div className={`app ${menuOpen ? "menu-open" : ""}`}>
      <aside className="sidebar">
        <Link href="/" className="brand"><Icon name="file" />Exam Generator</Link>
        <nav aria-label="Exam formats">
          <h2>Exam formats</h2>
          {!blueprints && !loadError && <div className="skeleton" aria-label="Loading" />}
          {blueprints?.map((b) => (
            <button key={b.id} className="format" aria-current={b.id === selected && !creating ? "true" : undefined}
              onClick={() => { setSelected(b.id); setCreating(false); setMenuOpen(false); }}>
              <Icon name="hash" /><span>{b.course_code}</span><small>{b.paper_type}, {b.total_marks}</small>
            </button>
          ))}
          <button className="new-format" onClick={() => { setCreating(true); setMenuOpen(false); }}><Icon name="plus" />New format</button>
        </nav>
        {blueprint && (
          <section>
            <h2>PDFs for {blueprint.course_code}</h2>
            {docs?.length === 0 && <p className="hint">None yet. Attach one from the message box.</p>}
            <ul className="docs">
              {docs?.map((d) => <li key={d.id}><Icon name="file" /><span title={d.file_name}>{d.file_name}</span><small>{d.total_pages} p.</small></li>)}
            </ul>
          </section>
        )}
      </aside>
      <button className="scrim" aria-label="Close menu" onClick={() => setMenuOpen(false)} />

      <main>
        <header className="topbar">
          <button className="icon-btn menu-btn" aria-label="Open menu" onClick={() => setMenuOpen(true)}><Icon name="menu" /></button>
          {!creating && blueprint && <Icon name="hash" />}
          <p>{creating ? "New exam format" : blueprint ? `${blueprint.course_code} ${blueprint.paper_type}` : "Exam Generator"}
            {!creating && blueprint && <small>{blueprint.total_marks} marks{docs && `, ${docs.length} ${docs.length === 1 ? "PDF" : "PDFs"}`}</small>}
          </p>
          {!creating && blueprint && (
            <>
              <button className="icon-btn" aria-label="Exam options" title="Exam options" popoverTarget="exam-options"><Icon name="more" /></button>
              <div id="exam-options" className="menu" popover="auto">
                <button popoverTarget="exam-options" popoverTargetAction="hide" disabled={busy} onClick={() => picker.current?.click()}><Icon name="attach" />Attach PDFs</button>
                <button popoverTarget="exam-options" popoverTargetAction="hide" onClick={() => setCreating(true)}><Icon name="plus" />New format</button>
                <button className="danger" popoverTarget="exam-options" popoverTargetAction="hide" disabled={busy || !messages.length} onClick={clearChat}><Icon name="trash" />Clear chat</button>
              </div>
            </>
          )}
        </header>

        {loadError && (
          <div className="banner" role="alert"><span>{loadError}</span><button className="btn" onClick={() => loadBlueprints()}>Try again</button></div>
        )}

        {creating ? (
          <div className="scroll">
            <BlueprintForm onCancel={() => setCreating(false)} onCreated={(id) => { setCreating(false); loadBlueprints(id); }} />
          </div>
        ) : (
          <>
            <div className="scroll">
              <div className="thread">
                {messages.length === 0 && blueprint && docs && job?.blueprintId !== selected && (
                  <div className="empty">
                    <h1>{docs.length ? "What should this exam cover?" : "Start with your course PDFs"}</h1>
                    <p>
                      {docs.length
                        ? `Name the topic for each CLO and the difficulty, like "CLO-1: normalization, CLO-2: joins, medium". I'll write a ${blueprint.total_marks}-mark ${blueprint.paper_type} paper with a marking guide, using only your PDFs.`
                        : `Attach notes or slides for ${blueprint.course_code}. Every question will come from them. Scanned PDFs won't work, because their text can't be read.`}
                    </p>
                    {!docs.length && <button className="btn primary" disabled={busy} onClick={() => picker.current?.click()}>Attach PDFs</button>}
                  </div>
                )}
                {messages.length === 0 && blueprints?.length === 0 && (
                  <div className="empty">
                    <h1>Create your first exam format</h1>
                    <p>A format sets the course, the CLOs and how many marks each question carries.</p>
                    <button className="btn primary" onClick={() => setCreating(true)}>New format</button>
                  </div>
                )}
                {messages.map((m) => <Entry key={m.id} role={m.role} at={m.at}>{m.paper && m.status && m.threadId ? (
                  <PaperView paper={m.paper} courseCode={blueprint?.course_code ?? ""} variant={m.variant ?? 1}
                    status={m.status} busy={busy} onApprove={() => approve(m.threadId!)} onRequestChanges={() => input.current?.focus()} />
                ) : (
                  <div className={`msg ${m.error ? "error" : ""}`} role={m.error ? "alert" : undefined}>{m.text}</div>
                )}</Entry>)}
                {job?.blueprintId === selected && <Entry role="assistant" at={job.startedAt}><Working job={job} /></Entry>}
                <div ref={end} />
              </div>
            </div>

            <form className="composer" onSubmit={send}>
              <input ref={picker} type="file" accept="application/pdf,.pdf" multiple hidden onChange={upload} />
              <textarea ref={input} rows={1} aria-label="Message" value={draft} placeholder={placeholder} disabled={!docs?.length}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
              <div className="composer-tools">
                <button type="button" className="icon-btn" aria-label="Attach PDFs" title="Attach PDFs" disabled={busy || !blueprint} onClick={() => picker.current?.click()}>
                  <Icon name="attach" />
                </button>
                <small>Enter to send, Shift + Enter for a new line</small>
                <button className="icon-btn send" aria-label={pending ? "Request changes" : "Send"} disabled={busy || !draft.trim() || !docs?.length}>
                  <Icon name="send" />
                </button>
              </div>
            </form>
          </>
        )}
      </main>
    </div>
  );
}
