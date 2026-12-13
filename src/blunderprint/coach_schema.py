"""Structure of the coach's weekly review. Imported only when the coach runs (pydantic is slow to import)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Weakness(BaseModel):
    title: str = Field(description="Short name of the habit, e.g. 'Leaves pieces undefended'")
    evidence: str = Field(description="The numbers from the data that show it")
    fix: str = Field(description="What to do about it, concrete enough to start today")


class PlanChange(BaseModel):
    action: Literal["add", "change", "remove"]
    task_id: int = Field(description="Id from the weekly plan table for change/remove; 0 for add")
    weekday: int = Field(description="0 = Monday ... 6 = Sunday; -1 = keep (change only)")
    area: str = Field(description="One of the plan areas; empty = keep (change only)")
    minutes: int = Field(description="Minutes per session; 0 = keep (change only)")
    title: str = Field(description="Short task title; empty = keep (change only)")
    detail: str = Field(description="What exactly to do, so the player can follow it without asking; empty = keep")
    reason: str = Field(description="Why, with the number from the data that supports it")


class Resource(BaseModel):
    name: str = Field(description="Exact title, author or product")
    kind: Literal["book", "course", "software", "coaching", "club", "tournament", "other"]
    verdict: Literal["buy now", "later", "already owned"]
    why: str
    when: str = Field(description="For 'later': the measurable condition that makes it worth getting; otherwise empty")


class Review(BaseModel):
    headline: str = Field(description="One sentence: the most important thing right now")
    assessment: str = Field(description="Two to four short paragraphs in Markdown: where the player stands and why")
    weaknesses: list[Weakness] = Field(description="The one to three habits that cost the most points, worst first")
    focus_this_week: str = Field(description="What to concentrate on this week, in two or three sentences")
    puzzle_theme: str = Field(description="This week's Lichess puzzle themes, names in quotes exactly as Lichess "
                                          "writes them, e.g. 'Fork', 'Mate in 2'; the app starts sessions from them")
    plan_changes: list[PlanChange] = Field(description="At most four changes to the weekly plan; empty if it fits")
    recommended_phase: int = Field(description="Training phase that fits now: 1, 2 or 3")
    phase_reason: str
    resources: list[Resource] = Field(description="Only resources the data gives a reason for; may be empty")
    club_and_coach: str = Field(description="Advice on club, over-the-board games and when a human trainer adds "
                                            "something this app can't")
    data_gaps: str = Field(description="What's missing or too thin to be sure about; empty if nothing")
    next_review_days: int = Field(description="Days until the next review is useful, usually 7")
