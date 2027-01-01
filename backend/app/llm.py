"""One place that knows how to talk to each model provider."""

import base64
import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from langchain_core.exceptions import (
    ContextOverflowError,
    ModelAuthenticationError,
    ModelInvalidRequestError,
    ModelNotFoundError,
    ModelPermissionDeniedError,
    ModelRateLimitError,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from openai import LengthFinishReasonError
from pydantic import BaseModel

from app import learning
from app.config import get_settings
from app.errors import PermanentError

log = logging.getLogger(__name__)

DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-6"
DEFAULT_MODELS = {"anthropic": DEFAULT_ANTHROPIC_MODEL, "google": "gemini-3.8-flash"}
# Models that accept a server-side retry on another model when a safety filter declines a request.
# Requirements about fraud, attacks or authentication can trip those filters by mistake.
_ANTHROPIC_FALLBACK_PREFIXES = (
    "claude-opus-5",
    "claude-sonnet-5-5",
    "claude-sonnet-5-6",
    "claude-fable-5-1",
    "claude-fable-5-2",
)

_TOO_LONG = "This is too long for the AI model to read at once. Split the document or change and try again."
_TOO_MUCH = "The analysis was too long for the model to finish. Split the document or design and try again."


class TooLong(PermanentError):
    """The text doesn't fit in one request, or the answer about it doesn't. A smaller piece can work."""


class ModelOutputError(Exception):
    """The model's answer was unusable. Asking again can work."""


def provider() -> str | None:
    """The provider in use, or None when no model is configured."""
    s = get_settings()
    keys = {"anthropic": s.anthropic_api_key, "openai": s.openai_api_key, "google": s.google_api_key}
    if s.llm_provider in ("none", "local"):
        return None
    if s.llm_provider == "auto":
        return next((name for name, key in keys.items() if key), None)
    if not keys[s.llm_provider]:
        raise RuntimeError(f"QAMIND_LLM_PROVIDER is {s.llm_provider}, but its API key is not set.")
    return s.llm_provider


def model_name() -> str | None:
    chosen = provider()
    if chosen is None:
        return None
    name = get_settings().llm_model or DEFAULT_MODELS.get(chosen)
    if name is None:
        raise RuntimeError(f"Set QAMIND_LLM_MODEL to the {chosen} model to use.")
    return name


@lru_cache
def _chat_model() -> BaseChatModel:
    s, chosen, name = get_settings(), provider(), model_name()
    if chosen == "anthropic":
        from langchain_anthropic import ChatAnthropic

        extra: dict[str, Any] = {}
        if name.startswith(_ANTHROPIC_FALLBACK_PREFIXES):
            extra = {"betas": ["server-side-fallback-2026-07-01"], "model_kwargs": {"fallbacks": "default"}}
        # Streaming keeps long answers from hitting HTTP timeouts.
        return ChatAnthropic(
            model=name,
            api_key=s.anthropic_api_key,
            max_tokens=s.llm_max_tokens,
            thinking={"type": "adaptive"},
            effort=s.llm_effort,
            streaming=True,
            **extra,
        )
    if chosen == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=name, api_key=s.openai_api_key)
    if chosen == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(model=name, google_api_key=s.google_api_key)
    raise RuntimeError("No model is configured.")


@dataclass
class Picture:
    label: str  # said to the model just before the picture
    png: bytes


def _content(user: str, pictures: list[Picture]) -> str | list[str | dict[str, Any]]:
    if not pictures:
        return user
    blocks: list[str | dict[str, Any]] = []
    for p in pictures:
        blocks.append({"type": "text", "text": p.label})
        data = base64.b64encode(p.png).decode()
        blocks.append({"type": "image", "base64": data, "mime_type": "image/png"})
    return [*blocks, {"type": "text", "text": user}]


def ask[T: BaseModel](
    schema: type[T], system: str, user: str, pictures: list[Picture] | None = None
) -> tuple[T, dict[str, int]]:
    """Ask the model for an answer that matches `schema`. Returns the answer and its token counts."""
    # json_schema rather than the default tool call: current Claude models reject forced tool calls.
    runnable = _chat_model().with_structured_output(schema, method="json_schema", include_raw=True)
    with_lessons = f"{user}\n\n{known}" if (known := learning.current()) else user
    messages = [SystemMessage(system), HumanMessage(_content(with_lessons, pictures or []))]
    for attempt in (1, 2):
        try:
            return _read(schema, _invoke(runnable, messages))
        except ModelOutputError as exc:
            if attempt == 2:
                raise
            log.warning("unusable model answer, asking again: %s", exc)
    raise AssertionError("unreachable")


def _brand() -> str:
    return {"anthropic": "Anthropic", "openai": "OpenAI", "google": "Google"}[provider() or ""]


def _invoke(runnable: Any, messages: list[Any]) -> dict[str, Any]:
    """Turn the failures that an administrator has to fix into messages that say so."""
    try:
        return runnable.invoke(messages)
    except (ModelAuthenticationError, ModelPermissionDeniedError) as exc:
        raise PermanentError(f"The {_brand()} API key was refused. Check the key in .env.") from exc
    except ContextOverflowError as exc:
        raise TooLong(_TOO_LONG) from exc
    except LengthFinishReasonError as exc:
        raise TooLong(_TOO_MUCH) from exc
    except ModelNotFoundError as exc:
        raise PermanentError(
            f"{_brand()} has no model called {model_name()}, or this key can't use it. "
            "Check QAMIND_LLM_MODEL in .env."
        ) from exc
    except ModelRateLimitError as exc:
        log.warning("rate limited: %s", exc)
        raise PermanentError(
            f"The {_brand()} usage limit was reached. Wait a while, or check the plan of this API key."
        ) from exc
    except ModelInvalidRequestError as exc:
        # Google answers an unknown key with a general "invalid request".
        if "api key" in str(exc).lower():
            raise PermanentError(f"The {_brand()} API key was refused. Check the key in .env.") from exc
        raise


def _read[T: BaseModel](schema: type[T], reply: dict[str, Any]) -> tuple[T, dict[str, int]]:
    raw = reply["raw"]
    meta = raw.response_metadata
    stop = str(meta.get("stop_reason") or meta.get("finish_reason") or "").lower()
    if stop in {"refusal", "content_filter", "safety"} or raw.additional_kwargs.get("refusal"):
        raise PermanentError("The AI model declined to analyze this.")
    if stop in {"max_tokens", "length"}:
        raise TooLong(_TOO_MUCH)
    if (
        stop == "schema_enforcement_failed"
        or reply["parsing_error"]
        or not isinstance(reply["parsed"], schema)
    ):
        raise ModelOutputError(f"stop={stop} error={reply['parsing_error']}")
    usage = raw.usage_metadata or {}
    return reply["parsed"], {
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
    }
