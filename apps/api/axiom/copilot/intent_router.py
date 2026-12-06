"""Hybrid question intent classification delegating to Phase 19 Question Understanding Engine."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from axiom.copilot.models import (
    ConversationFocusState,
    CopilotScopeMode,
    SemanticContextEnvelope,
    StructuredQuestionIntent,
)
from axiom.copilot.question_understanding import understand_question


@dataclass(slots=True)
class IntentClassification:
    intent: str
    sub_intents: list[str] = field(default_factory=list)
    confidence: float = 1.0
    matched_rule: str = "question_understanding"
    structured: StructuredQuestionIntent | None = None

    @property
    def primary_intent(self) -> str:
        return self.intent

    @property
    def operation_summary(self) -> str:
        if self.structured is not None:
            return (
                f"Understood '{self.structured.user_objective}' "
                f"(complexity={self.structured.complexity}, "
                f"sources={', '.join(self.structured.required_data_sources) or 'auto'})"
            )
        return f"Classified intent '{self.intent}'"


def classify_intent(
    question: str,
    *,
    page_type: str | None = None,
    context: SemanticContextEnvelope | None = None,
    focus_state: ConversationFocusState | None = None,
    scope_mode: CopilotScopeMode | None = None,
    db: Session | None = None,
) -> IntentClassification:
    """Classify arbitrary natural-language questions into structured Copilot intents."""
    eff_ctx = context or SemanticContextEnvelope(workspace_id="default", workspace_name="Default")
    if page_type and not context:
        from axiom.copilot.models import PageContext

        eff_ctx = SemanticContextEnvelope(
            workspace_id="default",
            workspace_name="Default",
            page_context=PageContext(page_type=page_type),  # type: ignore[arg-type]
        )
    eff_focus = focus_state or ConversationFocusState()
    structured = understand_question(
        question,
        context=eff_ctx,
        focus_state=eff_focus,
        scope_mode=scope_mode,
        db=db,
    )
    return IntentClassification(
        intent=structured.primary_intent,
        sub_intents=list(structured.secondary_intents),
        confidence=0.95 if not structured.needs_clarification else 0.45,
        matched_rule=f"phase19:{structured.user_objective}",
        structured=structured,
    )


classify_question_intent = classify_intent
