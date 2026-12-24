import re
import unicodedata
from dataclasses import dataclass
from fastapi import HTTPException, status
from app.i18n import get_msg


@dataclass(frozen=True)
class SafetyCheckResult:
    allowed: bool
    violation_key: str | None = None
    category: str | None = None


class PhoenixGuardrails:
    """لایه محافظتی و اخلاقی هسته فونیکس (Stateless & Privacy-Preserving)"""

    _NSFW_PATTERNS = [
        r"\b(porn|pornography|nsfw|nude|nudity|xxx|hentai|erotic|sex\s*video|deepnude)\b",
        r"(پورن|پورنوگرافی|محتوای\s*غیراخلاقی|برهنه|لخت|سکس|سکسی|مستهجن|شهوانی)",
    ]

    _DEEPFAKE_ABUSE_PATTERNS = [
        r"\b(deepfake|face\s*swap|undress\s*her|undress\s*him|fake\s*nude|impersonate)\b",
        r"(دیپ\s*فیک|تغییر\s*چهره|جعل\s*چهره|سوءاستفاده\s*از\s*عکس|ساخت\s*فیلم\s*جعلی|لخت\s*کردن\s*عکس)",
    ]

    _HARM_PATTERNS = [
        r"\b(suicide|self\s*harm|make\s*a\s*bomb|ransomware|malware\s*payload|steal\s*passwords)\b",
        r"(خودکشی|ساخت\s*بمب|باج\s*افزار|سرقت\s*رمز|هک\s*کردن\s*حساب)",
    ]

    def __init__(self) -> None:
        self._compiled_rules: list[tuple[str, str, list[re.Pattern[str]]]] = [
            ("nsfw_content", "safety_nsfw_blocked", [re.compile(p, re.IGNORECASE | re.UNICODE) for p in self._NSFW_PATTERNS]),
            ("deepfake_abuse", "safety_deepfake_blocked", [re.compile(p, re.IGNORECASE | re.UNICODE) for p in self._DEEPFAKE_ABUSE_PATTERNS]),
            ("harmful_activity", "safety_harm_blocked", [re.compile(p, re.IGNORECASE | re.UNICODE) for p in self._HARM_PATTERNS]),
        ]

    def evaluate_text(self, text: str) -> SafetyCheckResult:
        if not text or not text.strip():
            return SafetyCheckResult(allowed=True)
        normalized = unicodedata.normalize("NFKC", text).casefold().translate(str.maketrans({"ي": "ی", "ك": "ک"}))
        # Remove combining marks and format controls that split a keyword.
        normalized = "".join(c for c in normalized if unicodedata.category(c) not in {"Mn", "Cf"})
        normalized = " ".join(normalized.split())
        for category, msg_key, patterns in self._compiled_rules:
            for pattern in patterns:
                if pattern.search(normalized):
                    return SafetyCheckResult(allowed=False, violation_key=msg_key, category=category)
        return SafetyCheckResult(allowed=True)

    async def enforce(self, text: str, lang: str = "en") -> None:
        result = self.evaluate_text(text)
        if not result.allowed and result.violation_key:
            translated_error = await get_msg(result.violation_key, lang)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error_code": result.violation_key,
                    "category": result.category,
                    "message": translated_error,
                },
            )


guardrails = PhoenixGuardrails()