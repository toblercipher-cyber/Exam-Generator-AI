const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type PaperType = "Theory" | "Lab";

export interface CloItem {
  clo: string;
  plo: string | null;
  marks: number;
  question_structure: string[];
  topic_hint?: string | null;
}

export interface NewBlueprint {
  course_code: string;
  paper_type: PaperType;
  total_marks: number;
  clo_distribution: CloItem[];
}

export interface Blueprint extends NewBlueprint {
  id: string;
}

export interface PdfDoc {
  id: string;
  file_name: string;
  total_pages: number;
}

export interface Subpart {
  subpart_id: string;
  clo: string;
  plo: string | null;
  marks: number;
  question_text: string;
  rubric: { criterion: string; marks: number }[];
  source_pdf: string;
  page_number: number;
  exact_quote: string;
}

export interface Paper {
  paper_type: PaperType;
  total_marks: number;
  questions: { question_number: string; total_marks: number; subparts: Subpart[] }[];
}

export type PaperStatus = "pending_review" | "approved" | "refused";

export interface PaperResult {
  thread_id: string;
  status: PaperStatus;
  variant_number: number;
  paper_json: Paper | null;
  message: string | null;
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}/api/v1${path}`, init);
  } catch {
    throw new Error("Can't reach the backend. Check that it is running on port 8000, then try again.");
  }
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    // FastAPI sends a string for our own errors and a list for validation errors
    const text = Array.isArray(detail) ? detail.map((d) => d.msg).join(" ") : detail;
    throw new Error(text || `The backend returned an error (${res.status}). Try again.`);
  }
  return res.json();
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const getBlueprints = () => call<Blueprint[]>("/blueprints");

export const createBlueprint = (b: NewBlueprint) => call<{ blueprint_id: string }>("/blueprints", json(b));

export const getDocuments = (b: Blueprint) =>
  call<PdfDoc[]>(`/documents?${new URLSearchParams({ course_code: b.course_code, paper_type: b.paper_type })}`);

export function uploadPdfs(b: Blueprint, files: File[]) {
  const form = new FormData();
  form.append("course_code", b.course_code);
  form.append("paper_type", b.paper_type);
  files.forEach((f) => form.append("files", f));
  return call<{ documents: { file_name: string; total_pages: number; embedding_model: "gemini" | "local" }[] }>("/upload-pdfs", { method: "POST", body: form });
}

export const generatePaper = (blueprint_id: string, teacher_prompt: string) =>
  call<PaperResult>("/generate", json({ blueprint_id, teacher_prompt }));

export const reviewPaper = (thread_id: string, decision: "approve" | "reject", feedback = "") =>
  call<PaperResult>("/review", json({ thread_id, decision, feedback }));
