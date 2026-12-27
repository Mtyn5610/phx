"""One local request, with explicit skill or experimental model selection."""
import argparse
import json
from pathlib import Path
import re
import sys

MODEL_DIR = Path(__file__).resolve().parents[1] / "phoenix-model"
sys.path.insert(0, str(MODEL_DIR))
from duration import DIGITS, LIMIT, total

MAX_BYTES = 4096
MAX_ROWS = 32
CLOCK = r"([0-9]{1,2}):([0-5][0-9])"
SHIFT = re.compile(CLOCK + r" *(?:-|تا|[Tt][Oo]) *" + CLOCK)


def unavailable(reason, **details):
    return dict(source="unavailable", answer=None, error=reason, **details)


def workday(lines):
    """Require one format and chronological, nonoverlapping shifts within one day."""
    if not 1 <= len(lines) <= MAX_ROWS:
        return unavailable("row_count")
    kind = previous_end = None
    minutes = 0
    for index, line in enumerate(lines, 1):
        text = line.translate(DIGITS).strip(" ")
        shift = SHIFT.fullmatch(text)
        if shift:
            h, m, end_h, end_m = map(int, shift.groups())
            start, end = h * 60 + m, end_h * 60 + end_m
            if not start < end <= 1440:
                return unavailable("invalid_shift", row=index)
            if previous_end is not None and start < previous_end:
                return unavailable("overlap_or_order", row=index)
            previous_end = end
            amount = end - start
            current = "shifts"
        elif elapsed := re.fullmatch(CLOCK, text):
            h, m = map(int, elapsed.groups())
            amount = h * 60 + m
            current = "durations"
        else:
            return unavailable("invalid_row", row=index)
        if kind and kind != current:
            return unavailable("mixed_formats", row=index)
        kind = current
        minutes += amount
        if minutes > 1440:
            return unavailable("over_24_hours", row=index)
    return dict(source="deterministic", skill="workday", rows=len(lines),
                answer=f"{minutes // 60}:{minutes % 60:02d}")


def offline(text):
    """Explicit requests take precedence. Never retry a failed skill as another."""
    from units import convert
    from local_guide import lookup

    def clarify():
        return unavailable("clarify", examples=["work: 08:00-12:00", "۲ کیلومتر به متر",
                                                "guide: privacy", "راهنما: کارکرد روزانه"])

    text = text.strip(" ")
    prefix = re.match(r"^(work|workday|کارکرد|convert|تبدیل|guide|راهنما) *: *", text, re.I | re.ASCII)
    mode = prefix[1].lower() if prefix else ""
    body = text[prefix.end():] if prefix else text
    if not body or body.endswith("\n") or "\ufeff" in body:
        return clarify()
    if mode in ("work", "workday", "کارکرد") or (
            not mode and SHIFT.fullmatch(body.split("\n", 1)[0].translate(DIGITS).strip(" "))):
        return workday(body.split("\n"))
    if mode in ("guide", "راهنما") or (
            not mode and re.search(r"(?:^| )(?:phoenix|فونیکس)(?: |[?؟]|$)", body, re.I | re.ASCII)):
        guide = lookup(body)
        return dict(guide, skill="guide") if guide["answer"] else clarify()
    answer = convert(body)
    if answer:
        return dict(source="deterministic", skill="units", answer=answer)
    return unavailable("invalid_conversion") if mode else clarify()


def request(args, raw):
    if len(raw) > MAX_BYTES:
        return unavailable("input_too_large")
    try:
        text = raw.decode("utf-8-sig").replace("\r\n", "\n").removesuffix("\n")
    except UnicodeDecodeError:
        return unavailable("invalid_utf8")
    if args.mode in ("offline", "آفلاین"):
        return offline(text)
    if args.mode == "guide":
        from local_guide import lookup
        return lookup(text)
    if args.mode in ("convert", "تبدیل"):
        from units import convert
        answer = convert(text)
        return (dict(source="deterministic", skill="units", answer=answer)
                if answer else unavailable("invalid_conversion"))
    if not text:
        return unavailable("empty_input")
    if args.mode in ("work", "کارکرد"):
        return workday(text.split("\n"))
    if args.mode in ("sum", "جمع"):
        value = total(text) if len(raw) <= LIMIT else None
        return (dict(source="deterministic", skill="duration", answer=value)
                if value else unavailable("invalid_duration"))
    if not args.run or not args.confirm_experimental:
        return unavailable("trusted_run_and_consent_required")
    try:
        import torch
        from phoenix_model.mini_chat import answer, load_mini
        torch.set_num_threads(2)
        model, tokenizer = load_mini(args.run)
        result = answer(model, tokenizer, text, args.language, max_new_tokens=16)
    except (ImportError, OSError, ValueError, TypeError, KeyError, RuntimeError):
        return unavailable("mini_unavailable")
    if result["status"] != "complete":
        return unavailable(result["status"], engine="mini", experimental=True)
    return dict(source="experimental_mini", **result)


def read_input():
    if not sys.stdin.isatty():
        return sys.stdin.buffer.read(MAX_BYTES + 1)
    print("Enter UTF-8 rows. Finish with a blank line.", file=sys.stderr)
    data = bytearray()
    while len(data) <= MAX_BYTES:
        line = sys.stdin.buffer.readline(MAX_BYTES + 1 - len(data))
        if line in (b"", b"\n", b"\r\n"):
            break
        data.extend(line)
    return bytes(data)


def run(argv):
    parser = argparse.ArgumentParser(prog="main_client.py mini", description=__doc__)
    parser.add_argument("mode", choices=("offline", "آفلاین", "work", "کارکرد", "sum", "جمع", "ask", "guide", "convert", "تبدیل"),
                        help="offline: workday, units or Phoenix guide only, work: H:MM rows or start-end shifts, sum: H:MM + H:MM, ask: local Mini, guide: local docs, convert: 2 km to m")
    parser.add_argument("--run", type=Path, help="Trusted local Mini checkpoint for ask only")
    parser.add_argument("--confirm-experimental", action="store_true")
    parser.add_argument("--language", choices=("fa", "en", "code"), default="fa")
    args = parser.parse_args(argv)
    if args.mode != "ask" and (args.run or args.confirm_experimental):
        parser.error("Mini options require ask")
    result = request(args, read_input())
    if args.mode == "guide":
        sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False)+"\n").encode())
    else:
        print(json.dumps(result))
    return 2 if result["answer"] is None else 0
