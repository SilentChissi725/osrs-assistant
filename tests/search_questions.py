#!/usr/bin/env python3
"""Measures the wiki search with the real wiki copy, which is not in this repository.

    python3 tests/search_questions.py /path/to/pages.db

Needs PyYAML. It builds the search data in a temporary folder and changes nothing.
"""

import re
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "wiki-sync"))
from search.index import build  # noqa: E402
from search.query import Search  # noqa: E402

GOAL = {"search": 38 / 42, "search-players": 0.9, "answers": 0.9}


def main() -> int:
    failed = False
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "search.db"
        print(build(Path(sys.argv[1]), target))
        search = Search(target)
        for name, goal in GOAL.items():
            questions = yaml.safe_load((ROOT / "tests/questions" / f"{name}.yaml").read_text("utf-8"))
            good = 0
            for item in questions:
                hits = search.find(item["question"])
                titles = list(dict.fromkeys(hit.title for hit in hits))
                ok = bool(re.search(item["answer"], "\n".join(h.text for h in hits))) if "answer" in item else bool(set(titles) & set(item["pages"]))
                good += ok
                if not ok:
                    print(f"  not found: {item['question']} -> {titles}")
            failed |= good < goal * len(questions)
            print(f"{name}: {good} of {len(questions)}")
        search.close()
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
