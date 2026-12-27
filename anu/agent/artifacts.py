"""Things the user keeps: documents, spreadsheets, web pages and code."""

from typing import Literal

from pydantic import BaseModel, Field

from anu.core.db import new_id


class ArtifactArgs(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    kind: Literal["document", "spreadsheet", "html", "code"] = Field(
        description="document: letters, resumes, reports, notes, plans. spreadsheet: "
        "budgets, lists, timetables. html: a web page or small app. code: a program."
    )
    content: str = Field(
        min_length=1,
        max_length=100_000,
        description="The whole content. Markdown for a document. Markdown tables, one "
        "per sheet, each under a heading, for a spreadsheet. One self-contained file "
        "for html, with no outside links or libraries. Plain source for code.",
    )
    language: str = Field("", max_length=20, description="For code, such as python")


async def create_artifact(ctx, a: ArtifactArgs):
    ctx.card({"type": "artifact", "id": new_id(), **a.model_dump()})
    return (
        "It is on the user's screen, with buttons to open, edit and download it. "
        "Do not repeat its content; say in a sentence what you made."
    )
