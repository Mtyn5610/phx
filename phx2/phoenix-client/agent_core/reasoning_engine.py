from dataclasses import dataclass, field
from typing import Any
import re


@dataclass
class ReasoningPlan:
    intent: str
    missing_fields: list[str]
    questions: list[str]
    steps: list[str]
    ready_to_execute: bool


@dataclass
class AgentTurnResult:
    response_text: str
    plan: ReasoningPlan
    memory_updates: dict[str, Any] = field(default_factory=dict)


class MultiStepReasoningEngine:
    """موتور استدلال چندمرحله‌ای فونیکس روی دستگاه کاربر"""

    FITNESS_REQUIRED_FIELDS = {
        "goal": "هدف اصلی شما چیست؟ (کاهش وزن، عضله‌سازی، افزایش استقامت یا تناسب اندام عمومی)",
        "environment": "محل تمرین کجاست؟ (باشگاه بدنسازی یا تمرین در خانه بدون تجهیزات / با دمبل)",
        "days_per_week": "چند روز در هفته می‌توانید تمرین کنید؟ (مثلاً ۳ یا ۴ روز)",
        "injuries": "آیا آسیب‌دیدگی یا محدودیت حرکتی خاصی دارید؟ (اگر نه، بنویسید: خیر)",
    }

    def detect_intent(self, prompt: str) -> str:
        text = prompt.lower()
        if any(k in text for k in ["بدنسازی", "برنامه ورزشی", "تمرین", "عضله", "چربی سوزی", "workout", "fitness", "gym"]):
            return "fitness_planning"
        if any(k in text for k in ["کد", "پایتون", "باگ", "اسکریپت", "api", "code", "python", "debug"]):
            return "coding_and_analysis"
        if (any(k in text for k in ("بازار", "بیت کوین", "بیت‌کوین", "بیتکوین", "طلا", "ارز", "خبر", "اخبار"))
                or re.search(r"\b(?:markets?|crypto(?:currency|currencies)?|bitcoin|news|headlines?)\b", text)):
            return "market_research"
        return "general_assistant"

    def _extract_known_fitness_info(self, prompt: str, known_prefs: dict[str, Any]) -> dict[str, Any]:
        updates: dict[str, Any] = dict(known_prefs.get("fitness_profile") or {})
        text = prompt.strip()
        lower = text.lower()

        if any(w in lower for w in ["عضله", "حجم", "muscle", "bulk"]):
            updates["goal"] = "عضله‌سازی و افزایش حجم"
        elif any(w in lower for w in ["لاغری", "چربی", "کاهش وزن", "fat loss", "lose weight"]):
            updates["goal"] = "کاهش چربی و فرم‌دهی"
        elif any(w in lower for w in ["استقامت", "هوازی", "cardio", "stamina"]):
            updates["goal"] = "افزایش استقامت"

        if any(w in lower for w in ["باشگاه", "gym"]):
            updates["environment"] = "باشگاه بدنسازی"
        elif any(w in lower for w in ["خونه", "خانه", "home"]):
            updates["environment"] = "تمرین در خانه"

        digits = lower.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
        match = re.search(r"(?<!\d)([1-7])\s*(?:روز|days?)\b", digits)
        if match:
            updates["days_per_week"] = int(match.group(1))

        if any(w in lower for w in ["محدودیت ندارم", "آسیب ندارم", "آسیب‌دیدگی ندارم", "هیچ آسیب", "سالمم", "no injury", "no injuries"]) or lower.strip() in {"خیر", "نه", "no"}:
            updates["injuries"] = "بدون آسیب اعلام‌شده"
        elif any(w in lower for w in ["آسیب", "دیسک", "زانو", "کمر", "شانه", "injury", "pain"]):
            updates["injuries"] = text

        return updates

    def plan_turn(self, prompt: str, user_preferences: dict[str, Any]) -> ReasoningPlan:
        intent = self.detect_intent(prompt)
        if prompt.strip().casefold() in {"لغو", "انصراف", "cancel", "stop"}:
            intent = "general_assistant"
        elif intent == "general_assistant" and user_preferences.get("_pending_intent") == "fitness_planning":
            intent = "fitness_planning"

        if intent == "fitness_planning":
            profile = self._extract_known_fitness_info(prompt, user_preferences)
            missing = [f for f in self.FITNESS_REQUIRED_FIELDS if not profile.get(f)]
            questions = [self.FITNESS_REQUIRED_FIELDS[f] for f in missing]
            steps = [
                "بررسی هدف ورزشی و وضعیت بدنی ثبت‌شده در حافظه محلی",
                "تکمیل اطلاعات ضروری (محیط تمرین، تعداد روز و محدودیت‌ها)",
                "طراحی برنامه تمرینی مرحله‌به‌مرحله با گرم‌کردن، حرکات اصلی و ریکاوری",
            ]
            return ReasoningPlan(intent=intent, missing_fields=missing, questions=questions, steps=steps, ready_to_execute=len(missing) == 0)

        if intent == "coding_and_analysis":
            steps = [
                "تحلیل نیازمندی‌ها و تشخیص ورودی/خروجی مورد انتظار",
                "بررسی لبه‌های خطا (Edge Cases) و امنیت",
                "اجرای تست در محیط ایزوله (Sandbox) و ارائه کد نهایی",
            ]
            return ReasoningPlan(intent=intent, missing_fields=[], questions=[], steps=steps, ready_to_execute=True)

        if intent == "market_research":
            # This chat has no connected observation source. Never suggest a live fetch.
            return ReasoningPlan(intent=intent, missing_fields=[], questions=[],
                                 steps=[], ready_to_execute=False)

        return ReasoningPlan(
            intent=intent,
            missing_fields=[],
            questions=[],
            steps=["درک هدف اصلی کاربر و استفاده از ترجیحات محلی", "تدوین پاسخ ساختاریافته و عملیاتی"],
            ready_to_execute=True,
        )

    def build_response(self, prompt: str, user_preferences: dict[str, Any]) -> AgentTurnResult:
        plan = self.plan_turn(prompt, user_preferences)
        memory_updates: dict[str, Any] = {}

        if plan.intent == "market_research":
            message = (
                "در این گفت‌وگوی آفلاین منبع بازار یا خبر وصل نیست. "
                "داده‌ای دریافت نشد و نمی‌توانم قیمت یا خبر روز را تأیید کنم."
                if re.search(r"[آ-ی]", prompt) else
                "No market or news source is connected to this offline chat. "
                "No data was fetched. I cannot verify current prices or headlines."
            )
            return AgentTurnResult(message, plan)

        if plan.intent == "fitness_planning":
            profile = self._extract_known_fitness_info(prompt, user_preferences)
            memory_updates["fitness_profile"] = profile

            if not plan.ready_to_execute:
                q_lines = "\n".join(f"{idx + 1}. {q}" for idx, q in enumerate(plan.questions))
                response_text = (
                    "برای اینکه برنامه بدنسازی دقیق و ایمن برایتان بنویسم، لطفاً به این موارد کوتاه پاسخ دهید:\n"
                    f"{q_lines}"
                )
                return AgentTurnResult(response_text=response_text, plan=plan, memory_updates=memory_updates)

            response_text = (
                "اطلاعات اولیه ثبت شد و برنامه مرحله‌به‌مرحله آماده است:\n"
                f"- هدف: {profile.get('goal')}\n"
                f"- محیط تمرین: {profile.get('environment')}\n"
                f"- تعداد روز در هفته: {profile.get('days_per_week')}\n"
                f"- وضعیت آسیب‌دیدگی: {profile.get('injuries')}\n\n"
                "ساختار پیشنهادی هر جلسه:\n"
                "1. گرم‌کردن پویا (۵ تا ۸ دقیقه)\n"
                "2. حرکات چندمفصلی اصلی (۳ تا ۴ ست با استراحت کافی)\n"
                "3. حرکات تکمیلی و سرد کردن + ریکاوری"
            )
            return AgentTurnResult(response_text=response_text, plan=plan, memory_updates=memory_updates)

        step_lines = "\n".join(f"{idx + 1}. {s}" for idx, s in enumerate(plan.steps))
        response_text = f"مسیر استدلال برای درخواست شما ({plan.intent}):\n{step_lines}"
        return AgentTurnResult(response_text=response_text, plan=plan, memory_updates=memory_updates)