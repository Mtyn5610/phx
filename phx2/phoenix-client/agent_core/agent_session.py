from typing import Any
from agent_core.local_guardrails import local_guardrails as guardrails
from agent_core.local_model import LocalModelClient, ModelUnavailable
from agent_core.reasoning_engine import AgentTurnResult, MultiStepReasoningEngine, ReasoningPlan
from client_privacy.local_memory import PhoenixLocalMemory


class PhoenixClientAgent:
    """هماهنگ‌کننده سمت کلاینت برای اتصال موتور استدلال به حافظه محلی رمزنگاری‌شده"""

    def __init__(
        self,
        memory: PhoenixLocalMemory,
        reasoning_engine: MultiStepReasoningEngine | None = None,
        local_model: LocalModelClient | None = None,
    ) -> None:
        self.memory = memory
        self.reasoning_engine = reasoning_engine or MultiStepReasoningEngine()
        self._pending_intent: str | None = None
        self.local_model = local_model
        self._model_history: list[dict[str, str]] = []

    def reset_session_context(self) -> None:
        self._pending_intent = None
        self._model_history.clear()

    def handle_turn(self, prompt: str) -> AgentTurnResult:
        def denied() -> AgentTurnResult:
            message = "درخواست طبق سیاست محلی ایمنی پذیرفته نشد." if any("\u0600" <= c <= "\u06ff" for c in prompt) else "Request blocked by local safety policy."
            return AgentTurnResult(message, ReasoningPlan(intent="blocked", missing_fields=[], questions=[], steps=[], ready_to_execute=False))

        if not guardrails.evaluate_text(prompt).allowed:
            return denied()
        preferences: dict[str, Any] = self.memory.get_all_preferences()
        preferences["_pending_intent"] = self._pending_intent
        result = self.reasoning_engine.build_response(prompt, preferences)
        # The rule engine remains responsible for structured domain workflows.
        # The optional local model handles general/coding text only, not market
        # observations or fitness planning and never tools/side effects.
        cancel = prompt.strip().casefold() in {"لغو", "انصراف", "cancel", "stop"}
        if cancel:
            self.reset_session_context()
        use_model = (self.local_model is not None and not cancel
                     and result.plan.intent in {"general_assistant", "coding_and_analysis"})
        if use_model:
            model_messages = self._model_history + [{"role": "user", "content": prompt}]
            try:
                reply = self.local_model.complete(model_messages)
            except ModelUnavailable:
                message = ("مدل محلی در دسترس نیست یا پاسخ معتبری نداد."
                           if any("\u0600" <= c <= "\u06ff" for c in prompt)
                           else "The local model is unavailable or returned an invalid response.")
                return AgentTurnResult(message, ReasoningPlan(
                    intent="model_unavailable", missing_fields=[], questions=[],
                    steps=[], ready_to_execute=False))
            result = AgentTurnResult(reply, result.plan, result.memory_updates)

        if not guardrails.evaluate_text(result.response_text).allowed:
            return denied()
        if use_model:
            self._model_history = (model_messages + [
                {"role": "assistant", "content": result.response_text}
            ])[-LocalModelClient.MAX_HISTORY_MESSAGES:]
        elif not cancel:
            self._model_history.clear()
        self._pending_intent = result.plan.intent if result.plan.missing_fields else None

        for key, value in result.memory_updates.items():
            self.memory.set_preference(key, value)

        self.memory.append_history(role="user", content=prompt)
        self.memory.append_history(
            role="assistant",
            content=result.response_text,
            meta={
                "intent": result.plan.intent,
                "ready_to_execute": result.plan.ready_to_execute,
                "missing_fields": result.plan.missing_fields,
            },
        )
        self.memory.save()
        return result

    def get_ephemeral_context(self, history_limit: int = 6) -> dict[str, Any]:
        return self.memory.build_context_summary(history_limit=history_limit)