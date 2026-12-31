from fastapi import Header

BASE_MESSAGES: dict[str, str] = {
    "invalid_request": "Invalid request data.",
    "email_exists": "This email is already registered.",
    "invalid_credentials": "Invalid email or password.",
    "invalid_token": "Invalid or expired authentication token.",
    "user_not_found": "User account not found.",
    "tx_already_used": "This transaction hash has already been used.",
    "tx_not_found": "Transaction not found or not confirmed on the blockchain yet.",
    "invalid_recipient": "Transaction recipient does not match the official Phoenix treasury wallet.",
    "invalid_token_contract": "Payment was not made with the official Phoenix token.",
    "insufficient_amount": "Transferred token amount is less than the required plan price.",
    "subscription_activated": "Your subscription has been activated successfully.",
    "free_limit_reached": "Free usage limit reached. Upgrade to a subscription for unlimited access.",
    "vault_not_found": "No encrypted backup found for this account.",
    "vault_invalid": "Invalid encrypted backup envelope or ciphertext digest.",
    "vault_conflict": "The backup changed. Download the latest version before retrying.",
    "safety_nsfw_blocked": "Request blocked: Generating sexually explicit or immoral content is strictly prohibited.",
    "safety_deepfake_blocked": "Request blocked: Creating deepfakes or misusing another person's image is strictly prohibited.",
    "safety_harm_blocked": "Request blocked: Requests involving self-harm, violence, or malicious cyberattacks are prohibited.",
    "subscription_required_media": "Media generation requires an active subscription or available free quota.",
}

PERSIAN_OVERRIDES: dict[str, str] = {
    "invalid_request": "اطلاعات درخواست نامعتبر است.",
    "email_exists": "این ایمیل قبلاً ثبت شده است.",
    "invalid_credentials": "ایمیل یا رمز عبور اشتباه است.",
    "invalid_token": "توکن احراز هویت نامعتبر یا منقضی شده است.",
    "user_not_found": "حساب کاربری یافت نشد.",
    "tx_already_used": "این هش تراکنش قبلاً استفاده شده است.",
    "tx_not_found": "تراکنش در شبکه بلاک‌چین یافت نشد یا هنوز تایید نشده است.",
    "invalid_recipient": "آدرس مقصد تراکنش با کیف پول رسمی فونیکس مطابقت ندارد.",
    "invalid_token_contract": "پرداخت با توکن رسمی پروژه فونیکس انجام نشده است.",
    "insufficient_amount": "مبلغ توکن واریزی کمتر از هزینه پلن انتخابی است.",
    "subscription_activated": "اشتراک شما با موفقیت فعال شد.",
    "free_limit_reached": "سقف استفاده رایگان شما به پایان رسیده است. برای دسترسی نامحدود اشتراک تهیه کنید.",
    "vault_not_found": "هیچ بکاپ رمزنگاری‌شده‌ای برای این حساب یافت نشد.",
    "vault_invalid": "بسته رمزنگاری‌شده یا هش آن نامعتبر است.",
    "vault_conflict": "نسخهٔ بکاپ تغییر کرده است. قبل از تلاش دوباره آخرین نسخه را دریافت کنید.",
    "safety_nsfw_blocked": "درخواست مسدود شد: تولید محتوای غیراخلاقی یا مستهجن اکیداً ممنوع است.",
    "safety_deepfake_blocked": "درخواست مسدود شد: ساخت دیپ‌فیک یا سوءاستفاده از تصویر افراد اکیداً ممنوع است.",
    "safety_harm_blocked": "درخواست مسدود شد: درخواست‌های مرتبط با آسیب به خود، خشونت یا حملات سایبری ممنوع است.",
    "subscription_required_media": "تولید تصویر و ویدئو نیازمند اشتراک فعال یا سهمیه رایگان مجاز است.",
}


async def get_lang(accept_language: str | None = Header(default="en")) -> str:
    if not accept_language:
        return "en"
    primary = accept_language.split(",")[0].strip().lower()
    if primary.startswith("fa"):
        return "fa"
    return primary[:5] or "en"


async def get_msg(key: str, lang: str = "en") -> str:
    if lang.startswith("fa") and key in PERSIAN_OVERRIDES:
        return PERSIAN_OVERRIDES[key]
    return BASE_MESSAGES.get(key, key)