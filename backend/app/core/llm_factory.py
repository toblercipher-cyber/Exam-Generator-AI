"""Gemini embeddings + 3-layer LLM fallback (Gemini -> Groq -> OpenRouter)."""
from concurrent.futures import Future
from functools import lru_cache
from threading import Thread
from typing import Any, TypeVar

from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.core.config import get_settings

T = TypeVar("T", bound=BaseModel)
OPENROUTER_LIMIT_SECONDS = 90


def _time_limited(model: Runnable, seconds: int) -> Runnable:
    """OpenRouter keeps slow requests alive, so its own timeout never fires. This one always does."""
    def call(messages: Any) -> Any:
        future: Future = Future()

        def work() -> None:
            try:
                future.set_result(model.invoke(messages))
            except Exception as e:
                future.set_exception(e)

        Thread(target=work, daemon=True).start()
        return future.result(timeout=seconds)

    return RunnableLambda(call)


@lru_cache
def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    s = get_settings()
    s.require("google_api_key")
    return GoogleGenerativeAIEmbeddings(
        model="gemini-embedding-001",
        output_dimensionality=768,
        google_api_key=s.google_api_key,
    )


def _chat_models(temperature: float) -> list[BaseChatModel]:
    s = get_settings()
    s.require("google_api_key", "groq_api_key", "openrouter_api_key")
    return [
        ChatGoogleGenerativeAI(
            model="gemini-3.5-flash-lite", temperature=temperature,
            google_api_key=s.google_api_key, max_retries=1,
        ),
        ChatGroq(
            model="openai/gpt-oss-120b", temperature=temperature,
            api_key=s.groq_api_key, max_retries=1, reasoning_effort="low",  # Saves tokens for the answer
        ),
        ChatOpenAI(
            model="openrouter/free", base_url="https://openrouter.ai/api/v1",
            api_key=s.openrouter_api_key, temperature=temperature, max_retries=0,
            max_tokens=8000,  # Free models can ramble without end; cap them so requests finish
        ),
    ]


def get_llm_with_fallbacks(temperature: float = 0.0) -> Runnable:
    primary, *fallbacks = _chat_models(temperature)
    return primary.with_fallbacks(fallbacks)


def get_structured_llm(schema: type[T], temperature: float = 0.0) -> Runnable:
    """Structured output must be bound per model before chaining fallbacks."""
    # Groq's gpt-oss often answers in plain text when forced to call a tool; JSON schema mode is reliable.
    # OpenRouter's free models are the opposite: they often never finish in JSON schema mode.
    methods = {ChatGroq: {"method": "json_schema"}, ChatOpenAI: {"method": "function_calling"}}
    *models, last = (
        m.with_structured_output(schema, **methods.get(type(m), {})) for m in _chat_models(temperature)
    )
    primary, *fallbacks = [*models, _time_limited(last, OPENROUTER_LIMIT_SECONDS)]
    return primary.with_fallbacks(fallbacks)
