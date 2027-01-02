"""How Anu talks: styles the user can pick, and rules for tone asked for in a chat."""

from anu import prompts

STYLES = prompts.names("styles")


def prompt(style: str | None) -> str:
    rules = prompts.load("assistant/tone")
    if style not in STYLES:
        return rules
    return f"{rules}\nThe user's saved style is {prompts.load(f'styles/{style}')}"


# Why a reply was marked bad, and what to do about it. Only these fixed sentences
# reach the model, never text from the rated replies.
REASONS = ["long", "short", "wrong", "off", "unclear"]


def learned(reasons: list[str]) -> str:
    """Advice from reasons given at least twice, so one rating changes nothing."""
    advice = [
        prompts.load(f"ratings/{key}") for key in REASONS if reasons.count(key) >= 2
    ]
    if not advice:
        return ""
    return "From this user's ratings of earlier replies: " + "; ".join(advice) + "."
