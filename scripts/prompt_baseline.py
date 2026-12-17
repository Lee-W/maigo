"""Measure command source and directly linked Maigo documents, once per path."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from collections.abc import Callable

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(
    r"\]\((?:https://github\.com/Lee-W/maigo/blob/main/|\.\./)"
    r"((?:skills|agents|docs|commands)/[^)#\s]+\.md)(?:#[^)]*)?\)"
)


def measure(root: Path, count: Callable[[str], int]) -> dict:
    rows = {}
    for path in sorted((root / "commands").glob("*.md")):
        source = path.read_text(encoding="utf-8")
        links = sorted(set(LINK.findall(source)) - {path.relative_to(root).as_posix()})
        linked = {}
        for link in links:
            target = (root / link).resolve()
            if not target.is_relative_to(root.resolve()):
                raise ValueError(f"Outside plugin: {link}")
            linked[link] = count(target.read_text(encoding="utf-8"))
        rows[path.stem] = {
            "command": count(source),
            "direct_links": sum(linked.values()),
            "files": len(linked),
        }
    return rows


def main():
    import tiktoken  # type: ignore[import-not-found]

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compare",
        type=Path,
        help="Show token deltas against a previous JSON snapshot",
    )
    args = parser.parse_args()
    encoding = tiktoken.get_encoding("o200k_base")
    rows = measure(ROOT, lambda text: len(encoding.encode_ordinary(text)))
    if args.compare:
        previous = json.loads(args.compare.read_text(encoding="utf-8"))
        if previous["encoding"] != encoding.name:
            parser.error("Token encodings differ")
        old = previous["commands"]
        for name in sorted(old.keys() | rows.keys()):
            if name not in old or name not in rows:
                print(name, "new" if name in rows else "removed")
            else:
                print(
                    name,
                    *(
                        f"{key}={rows[name][key] - old[name][key]:+d}"
                        for key in ("command", "direct_links")
                    ),
                )
    else:
        print(json.dumps({"encoding": encoding.name, "commands": rows}, indent=2))


if __name__ == "__main__":
    main()
