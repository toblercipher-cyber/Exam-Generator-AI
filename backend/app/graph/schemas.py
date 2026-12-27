"""Pydantic schemas: blueprints, agent outputs, and API contracts."""
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

PaperType = Literal["Theory", "Lab"]
SUBPART_RE = re.compile(r"^(Q\d+)([a-z])$")


# --- Blueprint (course_blueprints.clo_distribution) ---
class SubpartSpec(BaseModel):
    subpart_id: str
    question_number: str
    marks: int
    clo: str
    plo: str | None


class CLODistributionItem(BaseModel):
    clo: str = Field(examples=["CLO-1"])
    plo: str | None = None  # Required for Lab; older Theory blueprints may have none
    marks: int = Field(gt=0)
    question_structure: list[str] = Field(examples=[["Q1a:4", "Q1b:3", "Q1c:4"]])
    topic_hint: str | None = None  # Older formats only: used when the teacher's prompt names no topic

    def subparts(self) -> list[SubpartSpec]:
        out: list[SubpartSpec] = []
        for entry in self.question_structure:
            sid, _, marks = entry.partition(":")
            m = SUBPART_RE.match(sid.strip())
            if not m or not marks.strip().isdigit():
                raise ValueError(f"Invalid question_structure entry '{entry}' (expected like 'Q1a:4').")
            out.append(SubpartSpec(subpart_id=sid.strip(), question_number=m.group(1),
                                   marks=int(marks), clo=self.clo, plo=self.plo))
        return out


class ExamBlueprint(BaseModel):
    course_code: str
    paper_type: PaperType
    total_marks: int = Field(gt=0)
    clo_distribution: list[CLODistributionItem] = Field(min_length=1)

    @model_validator(mode="after")
    def _consistent(self) -> "ExamBlueprint":
        seen: set[str] = set()
        for item in self.clo_distribution:
            if self.paper_type == "Lab" and not item.plo:
                raise ValueError(f"{item.clo}: Lab blueprints require a PLO.")
            subs = item.subparts()
            if sum(s.marks for s in subs) != item.marks:
                raise ValueError(f"{item.clo}: question_structure marks do not sum to {item.marks}.")
            for s in subs:
                if s.subpart_id in seen:
                    raise ValueError(f"Duplicate subpart '{s.subpart_id}'.")
                seen.add(s.subpart_id)
        if sum(i.marks for i in self.clo_distribution) != self.total_marks:
            raise ValueError("Sum of CLO marks must equal total_marks.")
        return self

    def subparts(self) -> list[SubpartSpec]:
        return [s for item in self.clo_distribution for s in item.subparts()]

    def question_totals(self) -> dict[str, int]:
        totals: dict[str, int] = {}
        for s in self.subparts():
            totals[s.question_number] = totals.get(s.question_number, 0) + s.marks
        return dict(sorted(totals.items(), key=lambda kv: int(kv[0][1:])))


# --- Agent 1: Reader output ---
class ExtractedFact(BaseModel):
    chunk_id: int = Field(description="Number of the chunk this comes from.")
    kind: Literal["fact", "definition", "formula", "lab_step", "example"]
    content: str
    exact_quote: str = Field(description="Verbatim span copied character-for-character from the chunk.")


class ReaderOutput(BaseModel):
    facts: list[ExtractedFact]


# --- Agent 2: Writer output ---
class RubricCriterion(BaseModel):
    criterion: str
    marks: int


class DraftSubpart(BaseModel):
    subpart_id: str
    fact_id: int = Field(description="Number of the verified fact this question is based on.")
    question_text: str
    rubric: list[RubricCriterion]


class DraftPaper(BaseModel):
    subparts: list[DraftSubpart]


# --- Final paper: Writer's text plus marks, CLOs and evidence added by code ---
class SubpartItem(BaseModel):
    subpart_id: str
    clo: str
    plo: str | None = None
    marks: int
    question_text: str
    rubric: list[RubricCriterion]
    source_pdf: str
    page_number: int
    exact_quote: str


class QuestionBlock(BaseModel):
    question_number: str
    total_marks: int
    subparts: list[SubpartItem]


class GeneratedPaper(BaseModel):
    paper_type: PaperType
    total_marks: int
    questions: list[QuestionBlock]


# --- Agent 3: Harness semantic verdict / query rewrite ---
class HarnessVerdict(BaseModel):
    passed: bool
    issues: list[str] = Field(default_factory=list)


class SearchQueries(BaseModel):
    queries: list[str]


# --- API contracts ---
class UploadedPdf(BaseModel):
    document_id: str
    file_name: str
    total_pages: int
    chunks: int
    embedding_model: Literal["gemini", "local"] = "gemini"


class UploadResponse(BaseModel):
    course_code: str
    paper_type: PaperType
    documents: list[UploadedPdf]


class BlueprintResponse(BaseModel):
    blueprint_id: str


class GenerateRequest(BaseModel):
    blueprint_id: str
    teacher_prompt: str = Field(min_length=1)
    thread_id: str | None = None

    @field_validator("blueprint_id")
    @classmethod
    def _valid_uuid(cls, v: str) -> str:
        try:
            return str(UUID(v))
        except ValueError:
            raise ValueError("blueprint_id must be a valid UUID.") from None


class ReviewRequest(BaseModel):
    thread_id: str
    decision: Literal["approve", "reject"]
    feedback: str = ""


class PaperStatusResponse(BaseModel):
    thread_id: str
    status: Literal["pending_review", "approved", "refused"]
    variant_number: int
    paper_json: dict | None = None
    message: str | None = None
