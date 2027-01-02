"""Sends the model only the tools a message could need.

Tool descriptions are the largest part of a short request, and are paid for on every
model call. Nothing is taken away: an unsent tool can still run if it is asked for,
and in doubt everything is sent.
"""

import re
import unicodedata

from langchain_core.messages import AIMessage, HumanMessage

GROUPS = [
    (
        ("product_prices", "hotel_prices", "flight_prices"),
        r"price|cost|cheap|buy|shop|deal|hotel|flight|fare|offer|kharid|daam|kimat|"
        r"rupee|₹|under \d",
    ),
    (
        ("booking_link", "search_flights", "flight_prices"),
        r"book|ticket|flight|train|bus\b|buses|travel|trip|fly\b|journey",
    ),
    (
        ("stock_price", "weather", "convert_currency"),
        r"stock|share|nifty|sensex|market|weather|rain|temperature|forecast|mausam|"
        r"convert|currency|exchange|dollar|euro|pound|usd|rate",
    ),
    (
        ("make_quiz", "make_flashcards", "make_flowchart", "make_game"),
        r"quiz|flash|flowchart|game|test me|learn|stud|revis|diagram|chart|exam|"
        r"teach|practi|padh",
    ),
    (
        ("make_post",),
        r"insta|post\b|posts\b|reel|caption|hashtag|carousel|story|stories|social|"
        r"poster|flyer|banner|subtitle|marketing|promot",
    ),
    (
        ("write_messages",),
        r"whatsapp|message|msg|e-?mail|mail|invit|wish|greeting|birthday|anniversary|"
        r"apolog|sorry|sandesh|likh|shubhkamna",
    ),
    (
        ("give_ideas",),
        r"idea|brainstorm|creativ|name for|names|slogan|tagline|suggest|innovat|"
        r"unique|campaign|gift|sujha",
    ),
    (
        ("make_slides",),
        r"ppt|power ?point|slide|deck\b|presentation|pitch|keynote|seminar",
    ),
    (
        ("make_theme",),
        r"theme|skin\b|colou?r scheme|appearance|look of (?:anu|this|the app)",
    ),
    (
        ("create_artifact",),
        r"document|pdf|word|excel|sheet|file|resume|cv\b|letter|report|table|plan|"
        r"code|program|script|page|website|app\b|write|draft|make|create|build|"
        r"download|edit|change|banao|bana |likh|budget|list|email|mail",
    ),
    (
        ("create_image",),
        r"image|picture|photo|draw|paint|logo|poster|art\b|sketch|tasveer|wallpaper|"
        r"generat|banao",
    ),
    (
        ("show_images",),
        r"overview|show|look|what is|what's|tell me about|explain|describe|dikha|"
        r"product|place|review|pictur|photo|image",
    ),
    (
        ("create_task",),
        r"remind|track|alert|every |daily|weekly|monitor|watch|schedul|notify|"
        r"tomorrow|later|yaad",
    ),
]
MATCHERS = [(names, re.compile(rf"(?<![a-z])(?:{words})")) for names, words in GROUPS]
GROUPED = {name for names, _ in GROUPS for name in names}


def words_of(message) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return " ".join(p.get("text", "") for p in content if isinstance(p, dict))


def needed(names, messages) -> set[str]:
    """Which of these tools to describe to the model."""
    said = [words_of(m) for m in messages if isinstance(m, HumanMessage)][-3:]
    text = " ".join(said).lower()
    # The words above are English and Hinglish, so other scripts get everything.
    if any(c.isalpha() and "LATIN" not in unicodedata.name(c, "") for c in text):
        return set(names)
    wanted = {n for group, matcher in MATCHERS if matcher.search(text) for n in group}
    used = {
        call["name"]
        for m in messages
        if isinstance(m, AIMessage)
        for call in m.tool_calls
    }
    return {n for n in names if n not in GROUPED or n in wanted or n in used}
