from typing import Any
from agent_core.reasoning_engine import AgentTurnResult, MultiStepReasoningEngine
from client_privacy.local_memory import PhoenixLocalMemory


class PhoenixClientAgent:
    """هماهنگ‌کننده سمت کلاینت برای اتصال موتور استدلال به حافظه محلی رمزنگاری‌شده"""

    def __init__(
        self,
        memory: PhoenixLocalMemory,
        reasoning_engine: MultiStepReasoningEngine | None = None,
    ) -> None:
        self.memory = memory
        self.reasoning_engine = reasoning_engine or MultiStepReasoningEngine()
        self._pending_intent: str | None = None

    def handle_turn(self, prompt: str) -> AgentTurnResult:
        preferences: dict[str, Any] = self.memory.get_all_preferences()
        preferences["_pending_intent"] = self._pending_intent
        result = self.reasoning_engine.build_response(prompt, preferences)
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