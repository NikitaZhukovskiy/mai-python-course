from school_lab.models import Submission
from school_lab.reports import AnalysisContext, AnalysisReport, Finding, make_report


class DeclarationAnalyzer:
    analyzer_id = "declaration"
    analyzer_version = "1.0"

    def analyze(
        self, submission: Submission, context: AnalysisContext
    ) -> AnalysisReport:
        declaration = submission.ai_declaration
        if declaration.used:
            explanation = f"Указан инструмент {declaration.tool}. Цель применения — {declaration.purpose}."
        else:
            explanation = "Студент не заявил использование ИИ."
        review = declaration.used and not declaration.verified_by_student
        if review:
            explanation += " Требуется подтверждение проверки результата студентом."
        return make_report(
            submission,
            context,
            self.analyzer_id,
            self.analyzer_version,
            (Finding("rubric_feedback", None, (), explanation),),
            review_required=review,
        )
