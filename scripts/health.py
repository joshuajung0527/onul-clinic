"""Select a daily item from the editor-maintained health reading list."""

import json
from datetime import date
from pathlib import Path


TIP_FILE = Path(__file__).resolve().parents[1] / "static" / "data" / "health.json"


def get_tips(as_of: date) -> list[dict[str, str]]:
    tips = json.loads(TIP_FILE.read_text(encoding="utf-8"))
    first = as_of.toordinal() % len(tips)
    return tips[first:] + tips[:first]
