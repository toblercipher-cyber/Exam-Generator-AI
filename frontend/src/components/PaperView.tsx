import { useRef, useState } from "react";
import type { Paper, PaperStatus } from "@/lib/api";
import { Icon } from "./Icon";

interface Props {
  paper: Paper;
  courseCode: string;
  variant: number;
  status: PaperStatus | "replaced";
  busy: boolean;
  onApprove: () => void;
  onRequestChanges: () => void;
}

const STATUS_LABEL = { pending_review: "Waiting for your review", approved: "Approved", replaced: "Replaced by a newer version", refused: "" };

export function PaperView({ paper, courseCode, variant, status, busy, onApprove, onRequestChanges }: Props) {
  const [guide, setGuide] = useState(false);
  const ref = useRef<HTMLElement>(null);

  function print() {
    const el = ref.current;
    if (!el) return;
    el.classList.add("print-target");
    window.print();
    el.classList.remove("print-target");
  }

  return (
    <article className="paper" ref={ref}>
      {status === "pending_review" && <p className="assigned"><Icon name="user" />Assigned to you: review and approve</p>}
      <header className="paper-head">
        <h2>{courseCode} {paper.paper_type} Exam</h2>
        <p>Total marks: {paper.total_marks}</p>
      </header>

      {paper.questions.map((q) => (
        <section key={q.question_number} className="question">
          <h3><span>Question {q.question_number.replace(/^Q/, "")}</span><span className="marks">{q.total_marks} marks</span></h3>
          <ol>
            {q.subparts.map((s) => (
              <li key={s.subpart_id}>
                <span className="part">({s.subpart_id.slice(-1)})</span>
                <div>
                  <p className="question-text">{s.question_text}</p>
                  {guide && (
                    <div className="guide">
                      <ul>
                        {s.rubric.map((r, i) => <li key={i}><span>{r.criterion}</span><span className="marks">{r.marks}</span></li>)}
                      </ul>
                      <p>Tests {s.clo}{s.plo && `, ${s.plo}`}. From {s.source_pdf}, page {s.page_number}: “{s.exact_quote}”</p>
                    </div>
                  )}
                </div>
                <span className="marks">[{s.marks}]</span>
              </li>
            ))}
          </ol>
        </section>
      ))}

      <footer className="paper-foot">
        <p className={`status ${status}`}>Version {variant}. {STATUS_LABEL[status]}</p>
        <label className="toggle">
          <input type="checkbox" checked={guide} onChange={(e) => setGuide(e.target.checked)} />
          Show marking guide
        </label>
        <div className="actions">
          {status === "pending_review" && (
            <>
              <button className="btn" disabled={busy} onClick={onRequestChanges}>Request changes</button>
              <button className="btn primary" disabled={busy} onClick={onApprove}>Approve paper</button>
            </>
          )}
          {status === "approved" && <button className="btn primary" onClick={print}>Print or save as PDF</button>}
        </div>
      </footer>
    </article>
  );
}
