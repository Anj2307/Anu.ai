"""Streaming chat models with fallbacks and a simple circuit breaker."""

import asyncio
import logging
import time
from collections import deque
from contextvars import ContextVar

from langchain_core.messages import SystemMessage
from langchain_openai import ChatOpenAI
from openai import APIConnectionError, APITimeoutError

from anu.core.privacy import SHIELD, Restorer
from anu.services import providers

log = logging.getLogger(__name__)
FIRST_TOKEN_TIMEOUT = 45
PATIENCE = 15  # the same while another model is still left to try
THINKING = 25  # after this much thinking, the model is asked to just answer
QUICK = ContextVar("QUICK", default=False)  # small jobs need no thinking
COOL_DOWN = 30
RECONNECT = (1, 3, 6)  # seconds to wait when the connection drops


class LLMError(Exception):
    """Safe to show to the user."""


def text_of(message) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(p.get("text", "") for p in content if isinstance(p, dict))


def thought_of(message) -> str:
    """What a reasoning model wrote to itself before answering."""
    return message.additional_kwargs.get("reasoning_content") or ""


class ChatModel(ChatOpenAI):
    """ChatOpenAI drops the reasoning that OpenRouter and others send, so keep it."""

    def _convert_chunk_to_generation_chunk(self, chunk, *args, **kwargs):
        made = super()._convert_chunk_to_generation_chunk(chunk, *args, **kwargs)
        choices = chunk.get("choices")
        delta = (choices[0].get("delta") if choices else None) or {}
        thought = delta.get("reasoning") or delta.get("reasoning_content")
        if made and isinstance(thought, str):
            made.message.additional_kwargs["reasoning_content"] = thought
        return made


# These cache only what is marked. Others cache an unchanged start by themselves.
MARKED_CACHING = ("anthropic/", "google/gemini")


def mark_for_caching(model: str, messages: list) -> list:
    """Asks the provider to keep the unchanging start of the system prompt."""
    first = messages[0] if messages else None
    stable = first.additional_kwargs.get("stable") if first else None
    if not stable or not model.startswith(MARKED_CACHING):
        return messages
    start = {
        "type": "text",
        "text": first.content[:stable],
        "cache_control": {"type": "ephemeral"},
    }
    rest = {"type": "text", "text": first.content[stable:]}
    parts = [start, rest] if rest["text"] else [start]
    return [SystemMessage(parts), *messages[1:]]


class Offline(LLMError):
    """The provider could not be reached at all, so trying again may help."""


def is_offline(error) -> bool:
    return isinstance(error, APIConnectionError) and not isinstance(
        error, APITimeoutError
    )


class LLM:
    def __init__(self, settings):
        self.settings = settings
        self._clients: dict[str, ChatModel] = {}
        self._resting: dict[str, float] = {}
        self.record = None  # set by the app, to count tokens

    def _client(self, model: str, quick: bool = False):
        if (model, quick) not in self._clients:
            extra = {}
            think = self.settings.anu_reasoning
            if (quick or think) and "openrouter.ai" in self.settings.llm_base_url:
                how = {"enabled": False} if quick else {"effort": think}
                extra = {"extra_body": {"reasoning": how}}
            self._clients[model, quick] = ChatModel(
                base_url=self.settings.llm_base_url,
                api_key=self.settings.openrouter_api_key,
                model=model,
                timeout=120,
                max_retries=0,  # falling back to another model is faster
                stream_usage=True,  # reports how much came from the cache
                **extra,
            )
        return self._clients[model, quick]

    def _own_client(self, name: str, model: str):
        """With the user's key. Never cached, so no key outlives its run."""
        return ChatModel(
            base_url=providers.PROVIDERS[name].base_url,
            api_key=providers.KEYS.get()[name],
            model=model,
            timeout=120,
            max_retries=1,
            stream_usage=True,
        )

    def _order(self, preferred: str | None, vision: bool) -> list[str]:
        # The user's own model goes first, with Anu's OpenRouter models behind it.
        if own := providers.usable(preferred) or providers.usable(
            providers.CHOSEN.get()
        ):
            spare = self.settings.vision_models if vision else self.settings.models
            return [own, *(spare if self.settings.openrouter_api_key else [])]
        models = list(self.settings.vision_models if vision else self.settings.models)
        if preferred in models:
            models.sort(key=lambda m: m != preferred)
        # Models that just failed go last instead of being dropped.
        return sorted(models, key=lambda m: self._resting.get(m, 0) > time.monotonic())

    async def stream(self, messages, tools=None, model=None, vision=False):
        """Yield message chunks. Switches model only before anything was shown."""
        restorer = None
        if shield := SHIELD.get():
            messages, restorer = shield.hide_messages(messages), Restorer(shield)
        for wait in (*RECONNECT, None):
            try:
                async for chunk in self._try_models(messages, tools, model, vision):
                    yield restorer.chunk(chunk) if restorer else chunk
                if restorer and (rest := restorer.rest()):
                    yield rest
                return
            except Offline:
                if wait is None:
                    raise
                await asyncio.sleep(wait)

    async def _try_models(self, messages, tools, model, vision):
        candidates = self._order(model, vision)
        own = providers.usable(candidates[0])
        if not own and not self.settings.openrouter_api_key:
            raise LLMError(
                "No model key is configured. Add OPENROUTER_API_KEY to the .env file "
                "and restart Anu, or add your own key in Settings > Models."
            )
        # A lone model gets a second try, as free models often fail once.
        if len(candidates) == 1:
            candidates = candidates * 2
        error: Exception | None = None
        own_error: Exception | None = None
        todo = deque((name, QUICK.get()) for name in candidates)
        switched = set()  # models already tried both with and without thinking
        while todo:
            name, quick = todo.popleft()
            patience = PATIENCE if todo else FIRST_TOKEN_TIMEOUT
            began, thought = time.monotonic(), False
            provider, short = providers.split(name)
            client = (
                self._own_client(provider, short)
                if provider
                else self._client(name, quick)
            )
            runnable = client.bind_tools(tools) if tools else client
            started, real = False, ""
            chunks = aiter(runnable.astream(mark_for_caching(name, messages)))
            try:
                while True:
                    limit = None if started else patience
                    if thought and not started and not provider and not quick:
                        left = THINKING - (time.monotonic() - began)
                        limit = max(0.01, min(limit, left))
                    try:
                        chunk = await asyncio.wait_for(anext(chunks), limit)
                    except StopAsyncIteration:
                        break
                    if text_of(chunk) or chunk.tool_call_chunks:
                        if not started and own and not provider:
                            self._say_fallback(own, own_error)
                        started = True
                    thought = thought or bool(thought_of(chunk))
                    real = chunk.response_metadata.get("model_name") or real
                    if usage := getattr(chunk, "usage_metadata", None):
                        read = usage.get("input_token_details", {}).get("cache_read")
                        log.info(
                            "%s: %s tokens in, %s of them cached",
                            name,
                            usage.get("input_tokens"),
                            read or 0,
                        )
                        if self.record:
                            await self.record(name, usage)
                    yield chunk
                if started:
                    self._resting.pop(name, None)
                    if (used := providers.USED.get()) is not None:
                        used.append(real or name)
                    return
                error = LLMError("empty reply")
            except Exception as exc:
                error = exc
                if started:
                    log.warning("Model %s broke off: %s", name, exc)
                    raise LLMError("The model stopped in the middle of its reply.")
            log.warning("Model %s failed: %s", name, error)
            if is_offline(error):  # not the model's fault, and the same for all
                raise Offline(
                    "Anu cannot reach the model provider. Check your internet "
                    "connection and try again."
                )
            # Some models must think, and others think for too long: try the other way.
            refused = quick and "easoning" in str(error)
            if not provider and name not in switched and (refused or thought):
                if not quick or refused:
                    switched.add(name)
                    todo.appendleft((name, not quick))
                    continue
            self._resting[name] = time.monotonic() + COOL_DOWN
            if provider:
                own_error = error
        if own:
            raise LLMError(self._explain_own(own_error, providers.split(own)[0]))
        raise LLMError(self._explain(error))

    @staticmethod
    def _explain(error) -> str:
        status = getattr(error, "status_code", None)
        if status in (401, 403):
            return "The model provider refused the API key. Check OPENROUTER_API_KEY."
        if status == 402:
            return "The model provider account is out of credit."
        if status == 429 and "per-day" in str(error):
            return (
                "Today's free requests are used up. They reset daily. To carry on now, "
                "add your own key in Settings > Models."
            )
        if status in (429, 503):
            return "The model providers are busy right now. Try again in a minute."
        return "The model is not responding right now. Please try again."

    def _say_fallback(self, own: str, error) -> None:
        if tell := providers.NOTICE.get():
            why = self._explain_own(error, providers.split(own)[0])
            tell(f"{why} Anu's OpenRouter model answered instead.")

    @staticmethod
    def _explain_own(error, name: str) -> str:
        label = providers.PROVIDERS[name].label
        status = getattr(error, "status_code", None)
        if status in (401, 403):
            return f"{label} refused your key. Check it in Settings > Models."
        if status in (402, 429):
            return f"Your {label} account is out of credit or over its limit."
        if status == 404:
            return f"{label} does not offer that model to your key. Pick another."
        return f"{label} is not responding right now. Please try again."

    async def complete(self, messages) -> str:
        """For small jobs in the background, such as naming a chat."""
        before = QUICK.set(True)
        try:
            parts = [text_of(chunk) async for chunk in self.stream(messages)]
        finally:
            QUICK.reset(before)
        return "".join(parts).strip()
