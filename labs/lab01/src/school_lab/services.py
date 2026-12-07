from collections.abc import Callable
from importlib.metadata import entry_points

from .analyzers import LengthAnalyzer, MissingExplanationAnalyzer, TemplateAnalyzer
from .errors import AnalysisFailure
from .reports import AnalysisContext, AnalysisReport, Analyzer
from .repositories import SubmissionRepository
from .timing import timed
from .validation import validate_report


class AnalyzerRegistry:
    def __init__(self) -> None:
        self._factories: dict[str, Callable[[], Analyzer]] = {}

    def register(self, name: str, factory: Callable[[], Analyzer]) -> None:
        if not name.strip() or name in self._factories or not callable(factory):
            raise AnalysisFailure(f"Требуется фабрика с уникальным именем: {name!r}")
        self._factories[name] = factory

    def create(self, name: str) -> Analyzer:
        if name not in self._factories:
            raise AnalysisFailure(f"Неизвестный анализатор: {name}")
        try:
            analyzer = self._factories[name]()
        except Exception as exc:
            raise AnalysisFailure(f"Не удалось создать анализатор {name}") from exc
        if getattr(analyzer, "analyzer_id", None) != name or not callable(
            getattr(analyzer, "analyze", None)
        ):
            raise AnalysisFailure(f"Фабрика {name} нарушает контракт Analyzer")
        version = getattr(analyzer, "analyzer_version", None)
        if not isinstance(version, str) or not version.strip():
            raise AnalysisFailure(f"У анализатора {name} отсутствует версия")
        return analyzer


def build_registry(*, plugins: bool = True) -> AnalyzerRegistry:
    registry = AnalyzerRegistry()
    for factory in (LengthAnalyzer, TemplateAnalyzer, MissingExplanationAnalyzer):
        registry.register(factory.analyzer_id, factory)
    if plugins:
        for entry in entry_points(group="school_lab.analyzers"):
            try:
                factory = entry.load()
            except Exception as exc:
                raise AnalysisFailure(
                    f"Не удалось загрузить расширение {entry.name}"
                ) from exc
            registry.register(entry.name, factory)
    return registry


class AnalysisService:
    def __init__(
        self, repository: SubmissionRepository, registry: AnalyzerRegistry
    ) -> None:
        self.repository = repository
        self.registry = registry

    @timed
    def run(
        self, submission_id: str, analyzer_name: str, context: AnalysisContext
    ) -> AnalysisReport:
        value = self.repository.get(submission_id)
        if value is None:
            raise AnalysisFailure("Сдача не найдена")
        if value.assignment_id != context.assignment.assignment_id:
            raise AnalysisFailure("Контекст относится к другому заданию")
        analyzer = self.registry.create(analyzer_name)
        try:
            report = analyzer.analyze(value, context)
        except Exception as exc:
            raise AnalysisFailure(
                f"Ошибка при анализе {submission_id} модулем {analyzer_name}"
            ) from exc
        validate_report(report, value, context)
        if (report.analyzer_id, report.analyzer_version) != (
            analyzer_name,
            analyzer.analyzer_version,
        ):
            raise AnalysisFailure(
                "Идентификатор или версия анализатора в отчёте не совпадает с вызванным"
            )
        return report
