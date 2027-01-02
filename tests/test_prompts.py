"""The prompt files: all there, all used, and safe to edit."""

import re

import pytest

from anu import prompts
from anu.agent import tools
from anu.agent.styles import REASONS, STYLES
from anu.services import makers

FILES = sorted(p for p in prompts.HERE.rglob("*.md") if p.name != "README.md")
NAMES = [p.relative_to(prompts.HERE).with_suffix("").as_posix() for p in FILES]
CODE = "\n".join(
    p.read_text(encoding="utf-8")
    for p in prompts.HERE.parent.rglob("*.py")
    if p.parent != prompts.HERE
)


@pytest.mark.parametrize("name", NAMES)
def test_each_prompt_can_be_read(name):
    raw = (prompts.HERE / f"{name}.md").read_text(encoding="utf-8")
    assert raw.startswith("<!--"), "begin with a note saying when it is sent"
    text = prompts.source(name)
    assert text and "<!--" not in text and "{{>" not in text
    assert "\u2014" not in text  # Anu is told not to use this dash either
    for blank in prompts.BLANK.findall(text):
        assert name in ("makers/instructions", "makers/retry"), blank


def test_every_file_is_used():
    used = set()
    for value in vars(tools).values():
        for tool in value if isinstance(value, list) else [value]:
            if isinstance(tool, tools.Tool):
                used.add(f"tools/{tool.name}")
    used |= {f"styles/{s}" for s in STYLES} | {f"ratings/{r}" for r in REASONS}
    used |= {f"makers/{m}" for m in makers.MAKERS}
    used |= {"makers/care_learn", "makers/care_create"}
    used |= {f"shared/{n}" for n in prompts.names("shared")}
    sent = re.search(r"    sent = \{(.*?)\}", CODE, re.S)[1]  # in system_prompt
    parts = re.findall(r'"(\w+)":', sent)
    used |= {f"assistant/{n}" for n in parts}
    used |= set(re.findall(r"load\(\s*['\"]([\w/]+)['\"]", CODE))
    assert set(NAMES) - used == set(), "never sent"
    assert used - set(NAMES) == set(), "missing"


def test_how_a_file_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(prompts, "HERE", tmp_path)
    prompts.source.cache_clear()
    (tmp_path / "bit.md").write_text("<!-- note -->\nbe {{how}}", encoding="utf-8")
    (tmp_path / "all.md").write_text(
        "<!-- when\nit is sent -->\n\nFirst line\ngoes on, {{> bit}}:\n"
        "- one\n  wrapped\n- two\n\nNew \\\nstart",
        encoding="utf-8",
    )
    text = prompts.load("all", how="kind {{really}}")
    prompts.source.cache_clear()
    assert text == (
        "First line goes on, be kind {{really}}:\n- one wrapped\n- two\n\nNew\nstart"
    )
