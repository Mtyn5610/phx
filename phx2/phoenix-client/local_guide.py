"""Closed vocabulary lookup. The query never forms a path or command."""
import json
from pathlib import Path
import re

ASSET = Path(__file__).resolve().parents[1]/"phoenix-app/assets/guide_v1.json"


def lookup(text):
    lang = "fa" if re.search(r"[ء-غف-يپچژگکی]", text) else "en"
    out = dict(source="local_guide", label="راهنمای محلی", version=1, answer=None)
    if len(text.encode()) > 512 or not re.fullmatch(r"[a-zA-Zء-غف-يپچژگکی ؟?!.،,‌-]+", text):
        return dict(out, error="invalid_input")
    words = set(re.findall(r"[a-zء-غف-يپچژگکی]+", text.lower().translate(str.maketrans("يك", "یک"))))
    if not words:
        return dict(out, error="invalid_input")
    try:
        data = json.loads(ASSET.read_text(encoding="utf8"))
        if data["version"] != 1:
            raise ValueError()
        remaining = words.difference(data["neutral"].split())
        matches = []
        for topic in data["topics"]:
            keys = set(topic["keys"].split())
            if words & keys:
                matches.append(topic)
                remaining -= keys
        if len(matches) == 1 and not remaining:
            item = matches[0]
            return dict(out, topic=item["id"], answer=item[lang][1], path=item["path"])
        return dict(out, error="clarify", options=[t[lang][0] for t in matches or data["topics"]])
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        return dict(out, error="guide_unavailable")
