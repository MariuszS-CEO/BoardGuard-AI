"""Optional LLM layer built on LangChain, with a strict grounding guard.

Workflow for every narrative section and assistant answer:

1. ``app.services.analytics`` computes facts from tenant records.
2. ``app.ai.narrative`` / ``app.ai.assistant`` write grounded statements with citations (local engine).
3. If ``BG_LLM_PROVIDER=openai_compatible``, a LangChain chain (prompt | chat model | parser) rephrases
   each statement for the audience. Output that introduces a number or record reference that was not
   in the source, or that fails for any reason, is discarded and the local text is kept.

So the default demo needs no API key, and an LLM can improve tone but never change the facts.
"""

import logging
import re
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

from app.ai.narrative import Statement
from app.config import get_settings

log = logging.getLogger(__name__)
LOCAL_ENGINE = "local-rules-v1"
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_REF = re.compile(r"\b(?:[RFV]-\d+|INC-\d+)\b")


@lru_cache
def prompts() -> dict[str, Any]:
    raw = resources.files("app").joinpath("ai/prompts.toml").read_text(encoding="utf-8")
    return tomllib.loads(raw)


def example_questions() -> list[dict[str, str]]:
    return list(prompts()["examples"]["questions"])


def _numbers(text: str) -> set[str]:
    return {n.rstrip("0").rstrip(".") if "." in n else n for n in _NUMBER.findall(text.replace(",", ""))}


def is_grounded(source: str, candidate: str, *, max_ratio: float = 2.5) -> bool:
    """True when ``candidate`` adds no numbers or record references absent from ``source``."""
    candidate = candidate.strip()
    if not candidate or len(candidate) > max(200, int(len(source) * max_ratio)):
        return False
    if not _numbers(candidate) <= _numbers(source):
        return False
    return set(_REF.findall(candidate)) <= set(_REF.findall(source))


def build_chat_model() -> BaseChatModel | None:
    """Create the configured chat model, or ``None`` for the local engine."""
    settings = get_settings()
    if not settings.llm_enabled:
        return None
    try:
        from langchain_openai import ChatOpenAI
    except ImportError:  # pragma: no cover - depends on the optional extra
        log.warning("BG_LLM_PROVIDER is set but langchain-openai is not installed; using the local engine")
        return None
    key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
    return ChatOpenAI(
        model=settings.llm_model,
        base_url=settings.llm_base_url or None,
        api_key=key,
        timeout=settings.llm_timeout_seconds,
        temperature=0.2,
        max_retries=1,
    )


@dataclass
class NarrativeEngine:
    chat_model: BaseChatModel | None
    model_name: str = ""

    @property
    def name(self) -> str:
        return f"langchain:{self.model_name}" if self.chat_model is not None else LOCAL_ENGINE

    def rewrite(
        self, statements: list[Statement], *, tenant: str, audience: str
    ) -> tuple[list[Statement], str]:
        """Rephrase statements for an audience. Returns (statements, engine actually used)."""
        if self.chat_model is None or not statements:
            return statements, LOCAL_ENGINE
        p = prompts()
        chain = (
            ChatPromptTemplate.from_messages(
                [("system", p["narrative"]["system"]), ("human", p["narrative"]["human"])]
            )
            | self.chat_model
            | StrOutputParser()
        )
        aud = p["audiences"].get(audience, audience)
        try:
            outputs = chain.batch(
                [{"tenant": tenant, "audience": aud, "statement": s.text} for s in statements],
                config={"max_concurrency": 4},
            )
        except Exception:  # any provider/network error falls back to grounded local text
            log.exception("LLM narrative rewrite failed; keeping local narrative")
            return statements, LOCAL_ENGINE
        kept = 0
        result = []
        for s, out in zip(statements, outputs, strict=True):
            if is_grounded(s.text, out):
                result.append(Statement(out.strip(), s.citations))
                kept += 1
            else:
                log.warning("Discarded ungrounded LLM rewrite")
                result.append(s)
        return result, self.name if kept else LOCAL_ENGINE

    def answer(self, *, tenant: str, question: str, draft: str, facts: list[str]) -> tuple[str, str]:
        """Rephrase a grounded assistant answer. Returns (text, engine actually used)."""
        if self.chat_model is None:
            return draft, LOCAL_ENGINE
        p = prompts()
        chain = (
            ChatPromptTemplate.from_messages(
                [("system", p["assistant"]["system"]), ("human", p["assistant"]["human"])]
            )
            | self.chat_model
            | StrOutputParser()
        )
        source = draft + "\n" + "\n".join(facts)
        try:
            out = chain.invoke(
                {"tenant": tenant, "question": question, "facts": "\n".join(f"- {f}" for f in facts)}
            )
        except Exception:
            log.exception("LLM assistant answer failed; keeping local answer")
            return draft, LOCAL_ENGINE
        if not is_grounded(source, out, max_ratio=1.5):
            log.warning("Discarded ungrounded LLM answer")
            return draft, LOCAL_ENGINE
        return out.strip(), self.name


def get_engine() -> NarrativeEngine:
    settings = get_settings()
    return NarrativeEngine(build_chat_model(), settings.llm_model if settings.llm_enabled else "")
