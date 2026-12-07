"""Сравнение времени импорта упаковки из 12 сдач и построения 24 отчётов."""

from pathlib import Path
from statistics import median
from timeit import repeat

from school_lab.acceptance import SubmissionService
from school_lab.importer import import_source
from school_lab.models import Assignment
from school_lab.reports import AnalysisContext
from school_lab.repositories import InMemorySubmissionRepository
from school_lab.services import AnalysisService, build_registry
from school_lab.sources import JSONLSource


def main() -> None:
    source = JSONLSource(Path(__file__).parent / "data/submissions.jsonl")

    def fresh_import() -> None:
        import_source(source, SubmissionService(InMemorySubmissionRepository()))

    repo = InMemorySubmissionRepository()
    accepted = import_source(source, SubmissionService(repo)).accepted
    analysis = AnalysisService(repo, build_registry(plugins=False))
    context = AnalysisContext(
        Assignment(
            "assignment-01", "from typing import Iterable", ("Наличие функции solve",)
        )
    )

    def analyze_corpus() -> None:
        for submission_id in accepted:
            for name in ("length", "template"):
                analysis.run(submission_id, name, context)

    for label, action in (
        ("Импорт 12 сдач", fresh_import),
        ("Анализ, 24 отчёта", analyze_corpus),
    ):
        seconds = repeat(action, repeat=5, number=50)
        print(f"{label}: {median(seconds) * 1000 / 50:.3f} мс")


if __name__ == "__main__":
    main()
