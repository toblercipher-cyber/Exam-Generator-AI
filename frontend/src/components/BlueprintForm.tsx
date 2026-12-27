import { useState, type FormEvent } from "react";
import { createBlueprint, type PaperType } from "@/lib/api";
import { Icon } from "./Icon";

interface Row { plo: string; topic: string; questions: string }
const emptyRow = (): Row => ({ plo: "", topic: "", questions: "" });

const split = (text: string) => text.split(",").map((s) => s.replace(/\s/g, "")).filter(Boolean);
const rowMarks = (r: Row) => split(r.questions).reduce((sum, q) => sum + (Number(q.split(":")[1]) || 0), 0);

export function BlueprintForm({ onCreated, onCancel }: { onCreated: (id: string) => void; onCancel: () => void }) {
  const [course, setCourse] = useState("");
  const [type, setType] = useState<PaperType>("Theory");
  const [rows, setRows] = useState<Row[]>([emptyRow()]);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const total = rows.reduce((sum, r) => sum + rowMarks(r), 0);

  const edit = (i: number, patch: Partial<Row>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  async function submit(e: FormEvent) {
    e.preventDefault();
    const bad = rows.flatMap((r) => split(r.questions)).find((q) => !/^Q\d+[a-z]:[1-9]\d*$/.test(q));
    if (bad) return setError(`"${bad}" isn't a valid question. Write it like Q1a:4.`);
    const empty = rows.findIndex((r) => rowMarks(r) === 0);
    if (empty >= 0) return setError(`Add at least one question to CLO-${empty + 1}, like Q1a:4.`);
    setSaving(true);
    setError("");
    try {
      const res = await createBlueprint({
        course_code: course.trim(),
        paper_type: type,
        total_marks: total,
        clo_distribution: rows.map((r, i) => ({
          clo: `CLO-${i + 1}`,
          plo: r.plo.trim() || null,
          marks: rowMarks(r),
          question_structure: split(r.questions),
          topic_hint: r.topic.trim() || null,
        })),
      });
      onCreated(res.blueprint_id);
    } catch (err) {
      setError((err as Error).message);
      setSaving(false);
    }
  }

  return (
    <form className="blueprint-form" onSubmit={submit}>
      <h1>New exam format</h1>
      <p className="hint">Set the course and how marks are split across its CLOs and PLOs. Write each question as number, part and marks, like Q1a:4.</p>
      <div className="fields">
        <label>Course code<input required value={course} onChange={(e) => setCourse(e.target.value)} placeholder="e.g. CS-301" /></label>
        <label>Paper type
          <select value={type} onChange={(e) => setType(e.target.value as PaperType)}>
            <option>Theory</option>
            <option>Lab</option>
          </select>
        </label>
      </div>

      {rows.map((r, i) => (
        <fieldset key={i}>
          <legend>CLO-{i + 1}<span className="marks">{rowMarks(r)} marks</span></legend>
          <div className="fields">
            <label>Topic to search for<input required value={r.topic} onChange={(e) => edit(i, { topic: e.target.value })} placeholder="e.g. stacks and queues" /></label>
            <label>Questions<input required value={r.questions} onChange={(e) => edit(i, { questions: e.target.value })} placeholder="e.g. Q1a:4, Q1b:3" /></label>
            <label className="short">{type === "Lab" ? "PLO" : "PLO (optional)"}<input required={type === "Lab"} pattern=".*\S.*" title="Enter a PLO, like PLO-1" value={r.plo} onChange={(e) => edit(i, { plo: e.target.value })} placeholder="e.g. PLO-1" /></label>
            {rows.length > 1 && (
              <button type="button" className="icon-btn" aria-label={`Remove CLO-${i + 1}`} onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}>
                <Icon name="remove" />
              </button>
            )}
          </div>
        </fieldset>
      ))}
      <button type="button" className="btn" onClick={() => setRows((rs) => [...rs, emptyRow()])}>Add CLO</button>

      {error && <p className="error" role="alert">{error}</p>}
      <div className="form-foot">
        <p>Total: <strong>{total} marks</strong></p>
        <button type="button" className="btn" onClick={onCancel}>Cancel</button>
        <button className="btn primary" disabled={saving}>{saving ? "Saving…" : "Save format"}</button>
      </div>
    </form>
  );
}
