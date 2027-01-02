"""The agent loop as a LangGraph graph: model -> tools -> model -> ... -> done."""

import asyncio
import json
import logging
import re
import time
from datetime import datetime
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.runtime import Runtime
from langsmith.run_helpers import trace
from pydantic import ValidationError

from anu import prompts
from anu.agent import budget, styles
from anu.agent.llm import QUICK, LLMError, Offline, text_of, thought_of
from anu.agent.plain import no_dashes, settled, split_next
from anu.agent.tools import RunContext, tools_for
from anu.commerce.orders import IST
from anu.core.db import new_id
from anu.services import flights, makers

log = logging.getLogger(__name__)
MAX_RESULT = 14_000
KEPT_RESULT = 3_000


class State(TypedDict):
    messages: Annotated[list, add_messages]
    steps: int
    done: bool


def read_args(reply, tool) -> dict:
    """The arguments from a tool call, or from JSON that was written as text."""
    for call in reply.tool_calls if reply else []:
        if call["name"] == tool.name:
            return call["args"]
    written = text_of(reply) if reply else ""
    start, end = written.find("{"), written.rfind("}")
    if start < 0 or end < start:
        raise ValueError(f"{tool.name} was not called")
    args = json.loads(written[start : end + 1])
    return args.get("arguments", args)


def without_pictures(messages: list) -> list:
    """Leaves the text that OCR found in them."""
    out = []
    for m in messages:
        if isinstance(m.content, list):
            m = HumanMessage(
                f"{text_of(m)}\n{prompts.load('assistant/picture_closed')}"
            )
        out.append(m)
    return out


async def stream(messages, specs, ctx: RunContext):
    """The model's chunks. When no model can look at pictures, their text must do."""
    if ctx.vision:
        started = False
        try:
            async for chunk in ctx.services.llm.stream(
                messages, specs, ctx.model, True
            ):
                started = True
                yield chunk
            return
        except Offline:
            raise
        except LLMError:
            if started or not ctx.picture_text:
                raise
            ctx.vision = False
    if ctx.picture_text:
        messages = without_pictures(messages)
    async for chunk in ctx.services.llm.stream(messages, specs, ctx.model, False):
        yield chunk


async def ask(messages, specs, ctx: RunContext):
    """Yields the model's chunks, passing its reasoning on to the user."""
    source = None
    async for chunk in stream(messages, specs, ctx):
        if thought := thought_of(chunk):
            # A new id means that another model took over.
            if ctx.think(thought, new=source != (chunk.id,)):
                source = (chunk.id,)
        yield chunk


async def plan_make(state: State, ctx: RunContext) -> AIMessage:
    """The user picked what to make, so the model only fills in that one tool."""
    [tool] = tools_for(ctx).values()
    messages, specs = state["messages"], [tool.spec()]
    # An image can always be made from the user's own words.
    for _ in range(1 if ctx.make == "image" else 3):
        try:
            whole = None
            async for chunk in ask(messages, specs, ctx):
                whole = chunk if whole is None else whole + chunk
            said = text_of(whole).strip() if whole else ""
            asks = "?" in said and "{" not in said and not whole.tool_calls
            if ctx.make == "image" and asks:
                return AIMessage(no_dashes(said))  # it needs to know more first
            args = read_args(whole, tool)
            args |= makers.FIXED.get(ctx.make, {})
            tool.args.model_validate(args)
            break
        except LLMError:
            if ctx.make != "image":
                raise
        except (ValueError, TypeError, AttributeError) as exc:
            log.info("%s was not usable: %s", tool.name, type(exc).__name__)
            # Some models cannot call tools, so the next try asks for plain JSON.
            problem = str(exc)[:600] if isinstance(exc, ValidationError) else ""
            schema = json.dumps(tool.args.model_json_schema())
            retry = prompts.load(
                "makers/retry",
                description=tool.description,
                schema=schema,
                problem=problem,
            )
            messages, specs = [*state["messages"], HumanMessage(retry)], None
    else:
        if ctx.make != "image":
            raise LLMError(
                "The model could not make this. Try again, or ask for fewer items."
            )
        words = next(text_of(m) for m in state["messages"][::-1] if m.content)
        args = {"prompt": words.strip()[:1500]}
    return AIMessage("", tool_calls=[{"id": new_id(), "name": tool.name, "args": args}])


def reminded(messages: list) -> list:
    """Weak models forget the rule about the follow-up unless it comes late."""
    reminder = prompts.load("assistant/follow_up_reminder")
    out = list(messages)
    for i in range(len(out) - 1, -1, -1):
        if out[i].type == "human":
            content = out[i].content
            if isinstance(content, str):
                content = f"{content}\n\n{reminder}"
            else:
                content = [*content, {"type": "text", "text": "\n\n" + reminder}]
            out[i] = out[i].model_copy(update={"content": content})
            break
    return out


SMALL_TALK = re.compile(
    r"(hi+|hey+|hello|hola|namaste|namaskar|good (morning|afternoon|evening|night)|"
    r"thanks?|thank you|ok(ay)?|bye|how are you|kaise ho|kya haal)\b[^\d]{0,40}",
    re.I,
)


async def call_model(state: State, runtime: Runtime[RunContext]):
    ctx = runtime.context
    ctx.emit({"type": "status", "text": "Thinking"})
    if ctx.make:
        planned = await plan_make(state, ctx)
        if planned.content:  # questions for the user instead of the thing
            ctx.text = planned.content
            ctx.emit({"type": "token", "text": ctx.text})
        return {"messages": [planned], "steps": 1}
    # On the last step no tools are offered, so the run always ends in an answer.
    final = state["steps"] + 1 >= ctx.services.settings.agent_max_steps
    specs = None
    if not final:
        tools = tools_for(ctx)
        saving = ctx.services.settings.anu_save_tokens
        send = budget.needed(tools, state["messages"]) if saving else set(tools)
        specs = [t.spec() for name, t in tools.items() if name in send]
    if ctx.text and not ctx.text.endswith("\n\n"):
        ctx.text += "\n\n"
        ctx.emit({"type": "token", "text": "\n\n"})
    whole = None
    answering, raw, sent = False, "", 0

    def show(ready: str):
        nonlocal sent
        if new := ready[sent:]:
            ctx.text += new
            ctx.emit({"type": "token", "text": new})
            sent = len(ready)

    sent_messages = state["messages"]
    if not ctx.background:
        sent_messages = reminded(sent_messages)
    if SMALL_TALK.fullmatch(ctx.asked.strip()):
        QUICK.set(True)  # a greeting needs no thinking; this lasts for this step only
    async for chunk in ask(sent_messages, specs, ctx):
        whole = chunk if whole is None else whole + chunk
        if text := text_of(chunk):
            if not answering:
                answering, ctx.seconds = True, time.monotonic() - ctx.began
            raw += text
            show(settled(split_next(raw, arriving=True)[0]))
    answer, ctx.suggestion = split_next(raw)
    show(no_dashes(answer))
    reply = AIMessage(
        content=answer,
        tool_calls=[] if final else whole.tool_calls,
        invalid_tool_calls=[] if final else whole.invalid_tool_calls,
    )
    return {"messages": [reply], "steps": state["steps"] + 1}


async def call_tools(state: State, runtime: Runtime[RunContext]):
    ctx = runtime.context
    message = state["messages"][-1]
    tools = tools_for(ctx)

    async def run(call):
        tool = tools.get(call["name"])
        step = {"id": call["id"], "label": tool.label if tool else "Trying a tool"}
        step["detail"] = ctx.step(call, step["label"])
        ctx.emit({"type": "step", **step, "done": False})
        if tool is None:
            result = f"Error: there is no tool named {call['name']}."
        else:
            with trace(call["name"], "tool", inputs=call["args"]) as span:
                result = (await tool(ctx, call["args"]))[:MAX_RESULT]
                failed = result if result.startswith("Error:") else None
                span.end(outputs={"result": result}, error=failed)
        ctx.calls.append(
            {
                "id": call["id"],
                "name": call["name"],
                "args": call["args"],
                "label": step["label"],
                "result": result[:KEPT_RESULT],
            }
        )
        ctx.emit({"type": "step", **step, "done": True})
        ctx.seconds = time.monotonic() - ctx.began
        return ToolMessage(content=result, tool_call_id=call["id"], name=call["name"])

    calls = message.tool_calls
    if all(c["name"] in tools and tools[c["name"]].parallel for c in calls):
        results = await asyncio.gather(*(run(c) for c in calls))
    else:
        # Anything that changes data runs in the order the model asked for.
        results = [await run(c) for c in calls]
    results += [
        ToolMessage(
            content="Error: the arguments were not valid JSON.",
            tool_call_id=call["id"],
            name=call["name"] or "unknown",
        )
        for call in message.invalid_tool_calls
    ]
    if ctx.make and results[0].content.startswith("Error: "):
        raise LLMError(results[0].content.removeprefix("Error: "))
    return {"messages": results, "done": bool(ctx.make)}


def next_step(state: State):
    last = state["messages"][-1]
    return "tools" if last.tool_calls or last.invalid_tool_calls else END


def build_graph():
    graph = StateGraph(State, context_schema=RunContext)
    graph.add_node("model", call_model)
    graph.add_node("tools", call_tools)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", next_step, ["tools", END])
    graph.add_conditional_edges(
        "tools", lambda state: END if state["done"] else "model", ["model", END]
    )
    return graph.compile()


GRAPH = build_graph()


async def run_agent(ctx: RunContext, messages: list):
    limit = ctx.services.settings.agent_max_steps * 2 + 5
    await GRAPH.ainvoke(
        {"messages": messages, "steps": 0},
        config={
            "recursion_limit": limit,
            "run_name": "Tracking task" if ctx.background else "Reply",
            # LangSmith groups the replies of one chat by this id.
            "metadata": {"session_id": ctx.conversation_id},
        },
        context=ctx,
    )


def system_prompt(
    ctx: RunContext, memories, summary: str, passages, project=None, learned=""
) -> SystemMessage:
    user = ctx.user
    settings = ctx.services.settings
    chatting = not ctx.background and not ctx.make
    searches = settings.tavily_api_key or settings.serpapi_api_key
    # In this order. Each is a file in prompts/assistant/, and is sent when it applies.
    sent = {
        "identity": True,
        "language": True,
        "conversation": True,
        "punctuation": True,
        "truth": True,
        "safety": True,
        "freshness": True,
        "prices": searches,
        "no_web": not searches,
        "pictures": settings.serpapi_api_key and chatting,
        "flights": flights.enabled(settings) and chatting,
    }
    parts = [
        prompts.load(f"assistant/{name}") for name, applies in sent.items() if applies
    ]
    if ctx.make == "image":
        say = prompts.load("makers/image")
        if not settings.anu_image_model:
            say += " " + prompts.load("makers/image_cannot_change")
        parts.append(say)
    elif ctx.make:
        parts.append(makers.instructions(ctx.make))
    if chatting:
        parts.append(prompts.load("assistant/follow_up"))
    if settings.anu_agent_features:
        parts.append(prompts.load("assistant/shopping"))
    if ctx.background:
        parts.append(prompts.load("assistant/scheduled_task"))
    profile = {
        "Name": user.name,
        "Phone": user.phone,
        "Delivery address": user.address,
    }
    known = "\n".join(f"- {k}: {v}" for k, v in profile.items() if v)
    if known:
        parts.append("The user's profile:\n" + known)
    parts.append(styles.prompt(user.style))
    if user.instructions:
        parts.append("The user's own instructions:\n" + user.instructions)
    if project:
        parts.append(
            f"This chat is part of the user's project '{project.name}'. "
            + (
                f"Its instructions:\n{project.instructions}"
                * bool(project.instructions)
            )
        )
    if learned:
        parts.append(learned)
    # Providers reuse the work done on an unchanged start of a prompt, so what
    # differs from one message to the next comes after this point.
    stable = "\n\n".join(parts)
    parts = [stable, f"It is {datetime.now(IST):%A %d %B %Y, %H:%M} in India."]
    if memories:
        parts.append(
            "What you remember (newest first; if two disagree, the newer is right):\n"
            + "\n".join(f"- {m}" for m in memories)
        )
    if summary:
        parts.append("Summary of the earlier part of this chat:\n" + summary)
    if ctx.documents:
        names = ", ".join(d.name for d in ctx.documents[:30])
        parts.append(f"The user's documents: {names}. Name the file you quote from.")
    if passages:
        text = "\n\n".join(
            f"[{p['file']}, part {p['part']}]\n{p['text']}" for p in passages
        )
        parts.append(f"<document_passages>\n{text}\n</document_passages>")
    return SystemMessage("\n\n".join(parts), additional_kwargs={"stable": len(stable)})
