"""Plans: how many tokens a day each person may use of the shared models.

ANU_PLANS lists them, such as "Free:50000,Plus:300000,Pro:0", where 0 has no limit.
The first is for everyone who was not given another. Without ANU_PLANS nobody is
limited. Replies from a user's own key cost the owner nothing, so they never count.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, func, select

from anu.commerce.orders import IST
from anu.core.db import Usage
from anu.services import providers


@dataclass(frozen=True)
class Plan:
    name: str
    tokens: int  # a day; 0 has no limit


def plans(settings) -> list[Plan]:
    out = []
    for part in settings.anu_plans.split(","):
        name, _, tokens = part.strip().partition(":")
        if name:
            try:
                out.append(Plan(name.strip(), max(0, int(tokens.replace("_", "")))))
            except ValueError:
                raise ValueError(
                    f'ANU_PLANS: "{part.strip()}" must look like Free:50000'
                )
    return out


def plan_of(settings, user) -> Plan | None:
    listed = plans(settings)
    return next(
        (p for p in listed if p.name == user.plan), listed[0] if listed else None
    )


async def used_today(db, user_id: str) -> int:
    today = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    own_key = [~Usage.model.startswith(f"{name}:") for name in providers.PROVIDERS]
    async with db.read() as s:
        return await s.scalar(
            select(
                func.coalesce(func.sum(Usage.input_tokens + Usage.output_tokens), 0)
            ).where(
                and_(*own_key),
                Usage.user_id == user_id,
                Usage.created_at >= today.timestamp(),
            )
        )


async def standing(services, user) -> dict | None:
    """The user's plan and what is left of it today."""
    if (plan := plan_of(services.settings, user)) is None:
        return None
    used = await used_today(services.db, user.id)
    return {"name": plan.name, "limit": plan.tokens, "used": used}


async def refusal(services, user, model: str | None = None) -> str:
    """Why this user may not start another reply now, or empty when they may."""
    name = providers.split(model or "")[0]
    if name and any(
        r.provider == name for r in await providers.rows(services.db, user.id)
    ):
        return ""
    now = await standing(services, user)
    if now is None or not now["limit"] or now["used"] < now["limit"]:
        return ""
    return (
        f"You have used today's {now['limit']:,} tokens of the {now['name']} plan. "
        "They are back after midnight, India time. To go on now, add your own key in "
        "Settings > Models and pick it at the top."
    )
