"""Everything Anu tells a model, as text files. See README.md in this folder."""

import re
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
NOTE = re.compile(r"<!--.*?-->\s*", re.S)
INCLUDE = re.compile(r"\{\{> *([\w/]+) *\}\}")
BLANK = re.compile(r"\{\{ *(\w+) *\}\}")


@lru_cache(maxsize=None)
def source(name: str) -> str:
    """The text of prompts/<name>.md with its notes removed and its lines joined."""
    text = NOTE.sub("", (HERE / f"{name}.md").read_text(encoding="utf-8")).strip()
    if not text:
        raise ValueError(f"The prompt {name}.md is empty")
    out = ""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            out = out.rstrip("\n") + "\n\n"
            continue
        # Lines are only wrapped for reading. A list item, or a line after one that
        # ends with a backslash, really starts on its own line.
        if out and not out.endswith("\n"):
            out += "\n" if line.startswith("- ") else " "
        out += line[:-1].rstrip() + "\n" if line.endswith("\\") else line
    return INCLUDE.sub(lambda found: source(found[1]), out)


def load(name: str, **values) -> str:
    """One prompt, with its {{blanks}} filled in."""
    return BLANK.sub(lambda found: str(values[found[1]]), source(name))


def names(folder: str) -> list[str]:
    """What is in a folder, such as the styles."""
    return sorted(p.stem for p in (HERE / folder).glob("*.md"))
