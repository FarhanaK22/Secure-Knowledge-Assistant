"""Thin LLM interface so the graph can be tested without a model server."""

from __future__ import annotations

from typing import Protocol

from ska.config import Settings


class LLM(Protocol):
    def complete(self, system: str, user: str) -> str: ...


class OllamaLLM:
    """Local model served by Ollama, called through LangChain."""

    def __init__(self, model: str, base_url: str) -> None:
        from langchain_ollama import ChatOllama

        self._chat = ChatOllama(
            model=model,
            base_url=base_url,
            temperature=0,
            num_ctx=8192,
            num_predict=384,
        )

    def complete(self, system: str, user: str) -> str:
        response = self._chat.invoke([("system", system), ("human", user)])
        content = response.content
        return content if isinstance(content, str) else str(content)


def build_llm(settings: Settings) -> LLM:
    return OllamaLLM(settings.llm_model, settings.ollama_base_url)
