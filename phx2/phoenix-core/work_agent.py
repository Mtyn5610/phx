import ctypes
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
import httpx

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")
TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN", "")
TG_CHAT_ID = str(os.getenv("TG_CHAT_ID", "")).strip()
TG_PROXY = os.getenv("TG_PROXY", "").strip() or None
POLL_INTERVAL_SEC = int(os.getenv("POLL_INTERVAL_SEC", "90"))

STATE_FILE = "agent_state.json"
CHECKLIST_FILE = "CHECKLIST.md"
REPORT_FILE = "TO_MAIN_CHAT.md"
PROJECT_ROOT = os.path.abspath(os.getcwd())

DEFAULT_CHECKLIST = """# چک‌لیست پروژه phoenix-core (گام ۸)

- [ ] بررسی property `is_subscribed` در `app/models.py` و هماهنگی با زمان UTC
- [ ] پیاده‌سازی و بررسی کسر اتمیک سهمیه کاربر در SQLAlchemy برای درخواست‌های هم‌زمان
- [ ] بررسی تنظیمات محیطی (.env) و آماده‌سازی اتصال به کلاینت یا استقرار
"""

ALLOWED_RUN_PREFIXES = (
    "pytest",
    "python -m pytest",
    "python -m unittest",
    "python -c",
)

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_AWAYMODE_REQUIRED = 0x00040000


def prevent_sleep(enable: bool = True) -> None:
    if os.name != "nt":
        return
    try:
        kernel32 = ctypes.windll.kernel32
        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_AWAYMODE_REQUIRED if enable else ES_CONTINUOUS
        kernel32.SetThreadExecutionState(flags)
    except Exception as exc:
        print(f"[WARN] SetThreadExecutionState failed: {exc}")


def tg_client() -> httpx.Client:
    return httpx.Client(
        timeout=25.0,
        proxy=TG_PROXY,
        trust_env=False,
        limits=httpx.Limits(max_keepalive_connections=0, max_connections=5),
    )


def send_telegram(text: str) -> None:
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("[TG_SKIPPED]", text)
        return
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    try:
        with tg_client() as client:
            r = client.post(url, json={"chat_id": TG_CHAT_ID, "text": text[:4000]})
            if r.status_code != 200:
                print(f"[TG_ERROR] {r.status_code}: {r.text}")
    except Exception as exc:
        print(f"[TG_EXC] {exc}")


def safe_path(rel_path: str) -> str | None:
    cleaned = rel_path.strip().lstrip("/\\")
    if not cleaned:
        return None
    # Resolve symlinks before enforcing the project boundary.
    root = os.path.realpath(PROJECT_ROOT)
    full = os.path.realpath(os.path.join(root, cleaned))
    if full != root and not full.startswith(root + os.sep):
        return None
    return full


def read_pdf_text(full_path: str, max_chars: int = 12000) -> str:
    if PdfReader is None:
        return "[PDF_ERR] کتابخانه pypdf نصب نیست. با دستور 'pip install pypdf' آن را نصب کنید."
    reader = PdfReader(full_path)
    parts: list[str] = []
    total = 0
    for idx, page in enumerate(reader.pages, start=1):
        txt = (page.extract_text() or "").strip()
        if not txt:
            continue
        chunk = f"--- صفحه {idx} ---\n{txt}"
        if total + len(chunk) > max_chars:
            parts.append(chunk[: max_chars - total])
            break
        parts.append(chunk)
        total += len(chunk)
    return "\n\n".join(parts) if parts else "[PDF_EMPTY] متنی از فایل PDF استخراج نشد."


def read_file_tool(rel_path: str) -> str:
    full = safe_path(rel_path)
    if not full or not os.path.isfile(full):
        return f"[READ_ERR] فایل پیدا نشد: {rel_path}"
    try:
        if full.lower().endswith(".pdf"):
            return read_pdf_text(full)
        with open(full, "r", encoding="utf-8", errors="replace") as f:
            return f.read(12000)
    except Exception as exc:
        return f"[READ_ERR] {exc}"


def write_file_tool(rel_path: str, content: str) -> str:
    full = safe_path(rel_path)
    if not full:
        return f"[WRITE_ERR] مسیر نامعتبر است: {rel_path}"
    try:
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(content)
        return f"[OK] فایل نوشته/به‌روز شد: {rel_path}"
    except Exception as exc:
        return f"[WRITE_ERR] {exc}"


def list_files_tool() -> str:
    found: list[str] = []
    skip_dirs = {".git", "__pycache__", "venv", ".venv", "node_modules", "phoenix-core-backup"}
    for root, dirs, files in os.walk(PROJECT_ROOT):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for fn in files:
            rel = os.path.relpath(os.path.join(root, fn), PROJECT_ROOT)
            found.append(rel)
            if len(found) >= 80:
                break
        if len(found) >= 80:
            break
    return "\n".join(found) if found else "فایلی یافت نشد."


def run_test_tool(cmd: str) -> str:
    cleaned = cmd.strip()
    try:
        parts = shlex.split(cleaned, posix=(os.name != "nt"))
    except ValueError:
        return f"[RUN_BLOCKED] دستور نامعتبر است: {cleaned}"

    # Only allow fixed test-runner commands; never pass user text to a shell.
    if parts in (["pytest"], ["pytest", "-q"]):
        argv = [sys.executable, "-m", "pytest", *parts[1:]]
    elif parts in (["python", "-m", "pytest"], ["python", "-m", "pytest", "-q"]):
        argv = [sys.executable, "-m", "pytest", *parts[3:]]
    elif parts == ["python", "-m", "unittest"]:
        argv = [sys.executable, "-m", "unittest"]
    else:
        return f"[RUN_BLOCKED] فقط اجرای استاندارد pytest/unittest مجاز است: {cleaned}"

    try:
        proc = subprocess.run(
            argv,
            shell=False,
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            check=False,
        )
        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        return f"[EXIT={proc.returncode}] {' '.join(argv)}\n{out.strip()[:2500]}"
    except Exception as exc:
        return f"[RUN_ERR] {exc}"

def ensure_checklist() -> str:
    full = safe_path(CHECKLIST_FILE)
    if full and not os.path.exists(full):
        write_file_tool(CHECKLIST_FILE, DEFAULT_CHECKLIST)
    return read_file_tool(CHECKLIST_FILE)


def ask_llm(prompt: str) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "num_predict": 900,
            "num_ctx": 4096,
            "temperature": 0.2,
        },
    }
    try:
        with httpx.Client(timeout=300.0, trust_env=False) as client:
            r = client.post(OLLAMA_URL, json=payload)
            r.raise_for_status()
            return (r.json().get("response") or "").strip() or "[EMPTY_OLLAMA_RESPONSE]"
    except Exception as exc:
        return f"[OLLAMA_ERR] {exc}"


def parse_and_run_actions(reply: str) -> list[str]:
    results: list[str] = []

    for m in re.finditer(r"\[READ:\s*([^\]]+)\]", reply):
        path = m.group(1).strip()
        res = read_file_tool(path)
        results.append(f"READ {path}:\n{res[:2500]}")

    for m in re.finditer(r"\[RUN:\s*([^\]]+)\]", reply):
        cmd = m.group(1).strip()
        results.append(run_test_tool(cmd))

    for m in re.finditer(r"<<<WRITE\s+([^\r\n]+)\r?\n(.*?)\r?\n>>>END_WRITE", reply, re.DOTALL):
        path = m.group(1).strip()
        body = m.group(2)
        results.append(write_file_tool(path, body))

    return results


def send_report_file_to_telegram(state: dict) -> None:
    full = safe_path(REPORT_FILE)
    if not full or not os.path.isfile(full):
        return
    try:
        with open(full, "r", encoding="utf-8", errors="replace") as f:
            content = f.read().strip()
        if not content:
            return
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if state.get("last_report_hash") == digest:
            return
        state["last_report_hash"] = digest
        send_telegram(f"📄 گزارش انتقال به چت اصلی ({REPORT_FILE}):\n\n{content[:3800]}")
    except Exception as exc:
        print(f"[REPORT_TG_ERR] {exc}")


def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            s = json.load(f)
        s.setdefault("last_update_id", 0)
        s.setdefault("pending_instructions", [])
        s.setdefault("last_tool_output", "")
        s.setdefault("last_report_hash", None)
        return s
    return {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "step": 0,
        "last_update_id": 0,
        "pending_instructions": [],
        "last_tool_output": "",
        "last_report_hash": None,
        "history": [],
    }


def save_state(state: dict) -> None:
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def poll_telegram_commands(state: dict) -> None:
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        return
    offset = int(state.get("last_update_id", 0)) + 1
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/getUpdates"
    try:
        with tg_client() as client:
            r = client.get(url, params={"offset": offset, "timeout": 2})
            if r.status_code != 200:
                print(f"[TG_POLL_ERR] {r.status_code}: {r.text}")
                return
            data = r.json()
    except Exception as exc:
        print(f"[TG_POLL_EXC] {exc}")
        return

    changed = False
    for upd in data.get("result", []):
        upd_id = upd.get("update_id")
        if isinstance(upd_id, int):
            state["last_update_id"] = max(int(state.get("last_update_id", 0)), upd_id)
            changed = True

        msg = upd.get("message") or upd.get("edited_message") or {}
        chat_id = str(msg.get("chat", {}).get("id", "")).strip()
        text = (msg.get("text") or "").strip()
        if not text or chat_id != TG_CHAT_ID:
            continue

        low = text.lower()
        if low in ("/ping", "پینگ"):
            send_telegram("pong - ایجنت آنلاین است.")
        elif low in ("/checklist", "چک لیست", "چک‌لیست"):
            send_telegram(ensure_checklist())
        elif low in ("/files", "فایلها", "فایل‌ها"):
            send_telegram(list_files_tool())
        elif low in ("/report", "گزارش"):
            report_txt = read_file_tool(REPORT_FILE)
            send_telegram(report_txt[:3900])
        else:
            state["pending_instructions"].append(text)
            send_telegram(f"دستور ثبت شد:\n{text}")

    if changed:
        save_state(state)


def sleep_with_poll(state: dict, total_sec: int, check_every: int = 5) -> None:
    elapsed = 0
    while elapsed < total_sec:
        step_sleep = min(check_every, total_sec - elapsed)
        time.sleep(step_sleep)
        elapsed += step_sleep
        poll_telegram_commands(state)


def main() -> None:
    prevent_sleep(True)
    state = load_state()
    checklist_text = ensure_checklist()
    files_list = list_files_tool()
    poll_telegram_commands(state)

    start_msg = f"ایجنت کدنویس ({OLLAMA_MODEL}) روی {PROJECT_ROOT} آماده شد."
    print(start_msg)
    send_telegram(start_msg)

    try:
        while True:
            poll_telegram_commands(state)
            state["step"] += 1
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            checklist_text = ensure_checklist()
            files_list = list_files_tool()
            instructions = list(state.get("pending_instructions", []))
            state["pending_instructions"] = []
            prev_tool_out = state.get("last_tool_output", "")

            prompt = (
                "تو یک ایجنت برنامه‌نویسی عمل‌گرا در پوشه پروژه هستی.\n"
                "ابزارهای در دسترس:\n"
                "- خواندن فایل یا PDF: [READ: مسیر_فایل]\n"
                "- اجرای تست: [RUN: pytest -q] یا [RUN: python -m unittest]\n"
                "- ساخت یا ویرایش فایل:\n"
                "<<<WRITE مسیر_فایل\n"
                "محتوای کامل فایل\n"
                ">>>END_WRITE\n\n"
                f"فایل‌های موجود در پروژه:\n{files_list}\n\n"
                f"محتوای فعلی {CHECKLIST_FILE}:\n{checklist_text}\n\n"
                f"خروجی ابزارهای گام قبل:\n{prev_tool_out}\n\n"
                f"دستورهای جدید کاربر:\n{json.dumps(instructions, ensure_ascii=False)}\n\n"
                f"گام: {state['step']} | زمان: {now}\n"
                "اولین بند انجام‌نشده (- [ ]) در چک‌لیست را قدم‌به‌قدم جلو ببر: ابتدا فایل‌های مرتبط یا PDF را با [READ: ...] بخوان، "
                "کد لازم را بنویس یا اصلاح کن، تست اجرا کن، CHECKLIST.md را به‌روز کن و در پایان هر گام فایل TO_MAIN_CHAT.md را "
                "با <<<WRITE TO_MAIN_CHAT.md ... >>>END_WRITE به‌روز کن تا شامل (۱) تسک و فایل‌ها (۲) خلاصه کار و (۳) خروجی یا خطای تست باشد."
            )

            reply = ask_llm(prompt)
            tool_results = parse_and_run_actions(reply)
            state["last_tool_output"] = "\n\n".join(tool_results)[-2500:] if tool_results else "هیچ اکشن فایلی در این گام اجرا نشد."
            state["history"].append({
                "time": now,
                "step": state["step"],
                "instructions": instructions,
                "tool_results": tool_results,
                "output": reply,
            })
            send_report_file_to_telegram(state)
            save_state(state)

            summary_tools = "\n".join(tool_results) if tool_results else "فقط گزارش/بررسی (بدون تغییر فایل)"
            report = f"[گام {state['step']}]\n{summary_tools}\n\n{reply[:1200]}"
            print(report)
            send_telegram(report)
            sleep_with_poll(state, POLL_INTERVAL_SEC)
    except KeyboardInterrupt:
        stop_msg = f"ایجنت متوقف شد در گام {state['step']}."
        print(stop_msg)
        send_telegram(stop_msg)
    finally:
        prevent_sleep(False)


if __name__ == "__main__":
    main()