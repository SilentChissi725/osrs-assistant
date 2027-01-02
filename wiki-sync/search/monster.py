"""The defence of monsters as numbers."""

from __future__ import annotations

import json
import re

from .clean import _find
from .money import _fields

NUMBERS = ("hitpoints", "def", "mage", "amagic", "dstab", "dslash", "dcrush", "dmagic", "dlight", "dstandard", "dheavy", "size")


def monster(code: str) -> str | None:
    """A monster can have more versions. The first one is the normal one, for example "Post-quest"."""
    box = _find(code, "Infobox Monster")
    if not box:
        return None
    named = _fields(box[2:-2])
    stats: dict[str, object] = {}
    for name in NUMBERS:
        value = re.match(r"\s*([+-]?\d[\d,]*)", named.get(name) or named.get(name + "1", ""))
        stats[name] = int(value.group(1).replace(",", "")) if value else 0
    if not stats["hitpoints"] or "def" not in named and "def1" not in named:
        return None
    kinds = re.sub(r"<!--.*?-->", "", named.get("attributes") or named.get("attributes1", ""), flags=re.S)
    stats["kinds"] = [kind.strip().lower() for kind in kinds.split(",") if kind.strip()]
    return json.dumps(stats)
