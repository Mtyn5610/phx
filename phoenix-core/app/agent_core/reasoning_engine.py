from dataclasses import dataclass, field
from typing import Any


@dataclass
class ReasoningPlan:
    intent: str
    missing_fields: list[str] = field(default_factory=list)
    ready_to_execute: bool = False


@dataclass
class AgentTurnResult:
    response_text: str
    plan: ReasoningPlan
    memory_updates: dict[str, Any] = field(default_factory=dict)


class MultiStepReasoningEngine:
    """
    تحلیل درخواست کاربر، تشخیص اطلاعات ناقص، پرسش مرحله‌ای
    و آماده‌سازی نقشه اجرا با استفاده از ترجیحات ذخیره‌شده در حافظه محلی.
    """

    def build_response(self, prompt: str, preferences: dict[str, Any]) -> AgentTurnResult:
        text = prompt.strip()
        lower = text.lower()
        updates: dict[str, Any] = {}

        # تشخیص قصد برنامه‌ریزی تمرینی یا سلامت در صورت وجود کلیدواژه‌های مرتبط
        if any(k in lower for k in ["تمرین", "بدنسازی", "ورزش", "fitness", "workout", "برنامه"]):
            profile = dict(preferences.get("fitness_profile") or {})

            if "هدف" in text or "goal" in lower:
                profile["goal"] = text
                updates["fitness_profile"] = profile
            if "روز" in text or "days" in lower or "هفته" in text:
                profile["days_per_week"] = text
                updates["fitness_profile"] = profile

            missing: list[str] = []
            if not profile.get("goal"):
                missing.append("goal")
            if not profile.get("days_per_week"):
                missing.append("days_per_week")

            if missing:
                questions: list[str] = []
                if "goal" in missing:
                    questions.append("هدف اصلی شما چیست (کاهش وزن، عضله‌سازی، یا افزایش استقامت)؟")
                if "days_per_week" in missing:
                    questions.append("در هفته چند روز و هر بار حدوداً چقدر زمان می‌توانید تمرین کنید؟")

                return AgentTurnResult(
                    response_text="برای اینکه برنامه دقیق و متناسب با شرایط شما بنویسم، این موارد را بفرمایید:\n- "
                    + "\n- ".join(questions),
                    plan=ReasoningPlan(
                        intent="fitness_planning",
                        missing_fields=missing,
                        ready_to_execute=False,
                    ),
                    memory_updates=updates,
                )

            return AgentTurnResult(
                response_text=(
                    f"برنامه پیشنهادی بر اساس پروفایل محلی شما آماده شد:\n"
                    f"- هدف: {profile.get('goal')}\n"
                    f"- زمان‌بندی: {profile.get('days_per_week')}\n"
                    f"در صورت نیاز به تغییر تجهیزات، سطح تجربه یا محدودیت حرکتی بگویید تا اصلاح کنم."
                ),
                plan=ReasoningPlan(
                    intent="fitness_planning",
                    missing_fields=[],
                    ready_to_execute=True,
                ),
                memory_updates=updates,
            )

        return AgentTurnResult(
            response_text=f"درخواست شما دریافت شد: «{text}». چطور می‌توانم دقیق‌تر کمکتان کنم؟",
            plan=ReasoningPlan(
                intent="general_chat",
                missing_fields=[],
                ready_to_execute=True,
            ),
            memory_updates=updates,
        )