import os
import sys
from dotenv   import load_dotenv
from supabase import create_client

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    print("SUPABASE_URL or SUPABASE_KEY is missing in .env.")
    sys.exit(1)

sb = create_client(SUPABASE_URL, SUPABASE_KEY)

BLUEPRINTS = [
    {
        "course_code":      "CS-301",
        "paper_type":       "Theory",
        "total_marks":      45,
        "clo_distribution": [
            {"clo": "CLO-1", "plo": None,    "marks": 11, "question_structure": ["Q1a:4", "Q1b:3", "Q1c:4"]},
            {"clo": "CLO-2", "plo": None,    "marks": 7,  "question_structure": ["Q2a:3", "Q2b:4"]},
            {"clo": "CLO-3", "plo": None,    "marks": 11, "question_structure": ["Q3a:3", "Q4a:8"]},
            {"clo": "CLO-4", "plo": None,    "marks": 16, "question_structure": ["Q4b:8", "Q4c:8"]},
        ],
    },
    {
        "course_code":      "CS-301L",
        "paper_type":       "Lab",
        "total_marks":      45,
        "clo_distribution": [
            {"clo": "CLO-1", "plo": "PLO-1", "marks": 11, "question_structure": ["Q1a:4", "Q1b:3", "Q1c:4"]},
            {"clo": "CLO-2", "plo": "PLO-2", "marks": 7,  "question_structure": ["Q2a:7"]},
            {"clo": "CLO-3", "plo": "PLO-3", "marks": 11, "question_structure": ["Q2b:8", "Q3a:3"]},
            {"clo": "CLO-4", "plo": "PLO-4", "marks": 16, "question_structure": ["Q3b:8", "Q3c:8"]},
        ],
    },
]


def main():
    for bp in BLUEPRINTS:
        # Check if already exists to avoid duplicates on re-run
        existing = (
            sb.table("course_blueprints")
            .select("id")
            .eq("course_code", bp["course_code"])
            .eq("paper_type",  bp["paper_type"])
            .execute()
        )
        if existing.data:
            print(f"{bp['course_code']} ({bp['paper_type']}) already exists — ID: {existing.data[0]['id']}")
            continue

        res = sb.table("course_blueprints").insert(bp).execute()
        print(f"{bp['course_code']} ({bp['paper_type']}) inserted — ID: {res.data[0]['id']}")


if __name__ == "__main__":
    main()