"""Демонстрация отчёта для одной сдачи встроенного корпуса."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from school_lab.acceptance import SubmissionService
from school_lab.importer import import_source
from school_lab.models import Assignment
from school_lab.reports import AnalysisContext
from school_lab.repositories import InMemorySubmissionRepository
from school_lab.services import AnalysisService, build_registry
from school_lab.sources import JSONLSource


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "analyzer",
        help="length, template, missing-explanation или установленный плагин",
    )
    parser.add_argument("submission_id", default="sub-001", nargs="?")
    args = parser.parse_args()
    data = Path(__file__).parent / "data"
    repo = InMemorySubmissionRepository()
    import_source(JSONLSource(data / "submissions.jsonl"), SubmissionService(repo))
    assignments = json.loads((data / "assignments.json").read_text(encoding="utf-8"))
    row = assignments[0]
    context = AnalysisContext(
        Assignment(
            row["assignment_id"], row["allowed_template"], tuple(row["requirements"])
        )
    )
    analysis = AnalysisService(repo, build_registry())
    report = analysis.run(args.submission_id, args.analyzer, context)
    print(json.dumps(asdict(report), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
