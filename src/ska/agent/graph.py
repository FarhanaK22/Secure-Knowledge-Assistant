"""LangGraph agent: route -> retrieve -> grade -> (rewrite once) -> answer -> cite check.

The caller's ``Principal`` travels in ``config["configurable"]["principal"]``,
never in the state or in any prompt, so the model cannot see or change it.
"""

from __future__ import annotations

import re
from typing import Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from ska.agent.llm import LLM
from ska.agent.prompts import (
    ANSWER_SYSTEM,
    CITE_SYSTEM,
    GRADE_SYSTEM,
    REWRITE_SYSTEM,
    ROUTE_SYSTEM,
)
from ska.config import REFUSAL_MESSAGE, Settings
from ska.models import Principal, RetrievedChunk
from ska.retrieval.retriever import SecureRetriever

MAX_REWRITES = 1
MAX_CONTEXT_CHUNKS = 5
MAX_QUERY_CHARS = 300

_BRACKET_RE = re.compile(r"\[([^\[\]]*)\]")
_LABEL_RE = re.compile(r"S(\d+)")
_LABEL_GROUP_RE = re.compile(r"\s*S\d+\s*(,\s*S\d+\s*)*")
_LABEL_MARK_RE = re.compile(r"\[\s*S\d+")


def _is_refusal(draft: str) -> bool:
    lowered = draft.strip().lower()
    return lowered.startswith("i don't know") or lowered.startswith("i do not know")


class AgentState(TypedDict, total=False):
    question: str
    query: str
    rewrites: int
    route: str
    retrieved: list[RetrievedChunk]
    relevant: bool
    draft: str
    answer: str
    citations: list[dict]
    status: str  # "answered" | "refused"


def initial_state(question: str) -> AgentState:
    return {"question": question, "query": question, "rewrites": 0}


def _principal(config: RunnableConfig) -> Principal:
    return config["configurable"]["principal"]


def _context_chunks(state: AgentState, low: float) -> list[RetrievedChunk]:
    usable = [r for r in state.get("retrieved", []) if r.score >= low]
    return usable[:MAX_CONTEXT_CHUNKS]


def _looks_like_policy_question(question: str) -> bool:
    """Skip the route LLM for typical employee policy questions (small models mis-route)."""
    if len(question) < 10:
        return False
    lowered = question.lower()
    hints = (
        "how ",
        "what ",
        "when ",
        "who ",
        "which ",
        "within ",
        " must ",
        " can ",
        "days",
        "hours",
        "leave",
        "salary",
        "approve",
        "policy",
        "incident",
        "password",
        "allowance",
        "budget",
        "quote",
        "holiday",
        "disciplinary",
        "meal",
        "hotel",
        "gift",
        "conflict",
        "severity",
        "escalat",
        "transaction",
    )
    return any(h in lowered for h in hints)


def _append_primary_citation(draft: str) -> str:
    text = draft.strip()
    if not text or _LABEL_MARK_RE.search(text):
        return draft
    if text.endswith((".", "!", "?")):
        return f"{text} [S1]"
    return f"{text}. [S1]"


def _citation(chunk) -> dict:
    return {
        "document": chunk.doc_title,
        "document_id": chunk.doc_id,
        "doc_id": chunk.doc_id,
        "doc_title": chunk.doc_title,
        "section_id": chunk.section_id,
        "section": chunk.section_title,
        "version": chunk.version,
        "date": chunk.date,
    }


def check_citations(
    draft: str, context: list[RetrievedChunk]
) -> tuple[str, list[dict]] | None:
    """Validate ``[S#]`` markers against the passages actually given.

    Returns ``(answer_text, citations)`` or ``None`` when the draft must be
    refused: no citation, or a citation that points at nothing we supplied.
    """
    if draft.strip().lower().startswith("i don't know") or draft.strip().lower().startswith(
        "i do not know"
    ):
        return None

    citations: list[dict] = []
    seen: set[tuple[str, str]] = set()
    invalid = False

    def replace(match: re.Match) -> str:
        nonlocal invalid
        body = match.group(1)
        if not _LABEL_GROUP_RE.fullmatch(body):
            return match.group(0)  # ordinary bracketed text, not a citation
        rendered = []
        for number in _LABEL_RE.findall(body):
            index = int(number) - 1
            if not 0 <= index < len(context):
                invalid = True
                continue
            chunk = context[index].chunk
            key = (chunk.doc_id, chunk.section_id)
            if key not in seen:
                seen.add(key)
                citations.append(_citation(chunk))
            rendered.append(f"[{chunk.doc_id} § {chunk.section_title}]")
        return "".join(rendered)

    text = _BRACKET_RE.sub(replace, draft).strip()
    if invalid or not citations or not text:
        return None
    return text, citations


def build_graph(retriever: SecureRetriever, llm: LLM, settings: Settings):
    high, low = settings.relevance_high, settings.relevance_low

    def route(state: AgentState) -> dict:
        question = state["question"].strip()
        if len(question) < 3 or not any(ch.isalnum() for ch in question):
            return {"route": "out_of_scope"}
        if _looks_like_policy_question(question):
            return {"route": "knowledge"}
        verdict = llm.complete(ROUTE_SYSTEM, question).strip().upper()
        return {"route": "out_of_scope" if "OUT_OF_SCOPE" in verdict else "knowledge"}

    def retrieve(state: AgentState, config: RunnableConfig) -> dict:
        found = retriever.search(_principal(config), state["query"], settings.top_k)
        return {"retrieved": found}

    def grade(state: AgentState) -> dict:
        retrieved = state.get("retrieved", [])
        if not retrieved:
            return {"relevant": False}
        top = retrieved[0].score
        if top >= high:
            return {"relevant": True}
        if top <= low:
            return {"relevant": False}
        passages = "\n\n".join(r.chunk.text for r in retrieved[:3])
        verdict = llm.complete(
            GRADE_SYSTEM,
            f"Question: {state['question']}\n\nPassages:\n{passages}",
        )
        return {"relevant": verdict.strip().upper().startswith("YES")}

    def rewrite(state: AgentState) -> dict:
        rewritten = llm.complete(REWRITE_SYSTEM, state["question"]).strip()
        rewritten = rewritten.splitlines()[0].strip() if rewritten else ""
        query = rewritten[:MAX_QUERY_CHARS] or state["question"]
        return {"query": query, "rewrites": state.get("rewrites", 0) + 1}

    def generate(state: AgentState) -> dict:
        context = _context_chunks(state, low)
        blocks = [
            f"[S{i}] ({r.chunk.doc_title} > {r.chunk.section_path})\n{r.chunk.text}"
            for i, r in enumerate(context, start=1)
        ]
        passages = chr(10).join(blocks)
        prompt = (
            f"Context:\n\n{passages}\n\nQuestion: {state['question']}\n\n"
            "Answer briefly and end every statement with its passage label, e.g. [S1]."
        )
        draft = llm.complete(ANSWER_SYSTEM, prompt)
        if context and not _is_refusal(draft) and not _LABEL_MARK_RE.search(draft):
            # Small models often give the right answer but forget the labels.
            # One repair pass; cite_check still refuses if labels are missing.
            draft = llm.complete(
                CITE_SYSTEM,
                f"Context:\n\n{passages}\n\nQuestion: {state['question']}\n\n"
                f"Draft answer: {draft}",
            )
        return {"draft": draft}

    def cite_check(state: AgentState) -> dict:
        context = _context_chunks(state, low)
        draft = state.get("draft", "")
        checked = check_citations(draft, context)
        if checked is None and context and not _is_refusal(draft):
            blocks = [
                f"[S{i}] ({r.chunk.doc_title} > {r.chunk.section_path})\n{r.chunk.text}"
                for i, r in enumerate(context, start=1)
            ]
            passages = chr(10).join(blocks)
            repaired = llm.complete(
                CITE_SYSTEM,
                f"Context:\n\n{passages}\n\nQuestion: {state['question']}\n\n"
                f"Draft answer: {draft}",
            )
            checked = check_citations(repaired, context)
        if (
            checked is None
            and settings.cite_fallback
            and context
            and not _is_refusal(draft)
        ):
            retrieved = state.get("retrieved", [])
            top = retrieved[0].score if retrieved else 0.0
            if top >= high:
                checked = check_citations(_append_primary_citation(draft), context)
        if checked is None:
            return {"status": "refused"}
        text, citations = checked
        return {"answer": text, "citations": citations, "status": "answered"}

    def refuse(state: AgentState) -> dict:
        return {"answer": REFUSAL_MESSAGE, "citations": [], "status": "refused"}

    def after_route(state: AgentState) -> Literal["retrieve", "refuse"]:
        return "retrieve" if state["route"] == "knowledge" else "refuse"

    def after_grade(state: AgentState) -> Literal["generate", "rewrite", "refuse"]:
        if state["relevant"]:
            return "generate"
        return "rewrite" if state.get("rewrites", 0) < MAX_REWRITES else "refuse"

    def after_cite(state: AgentState) -> Literal["end", "refuse"]:
        return "end" if state.get("status") == "answered" else "refuse"

    graph = StateGraph(AgentState)
    graph.add_node("route", route)
    graph.add_node("retrieve", retrieve)
    graph.add_node("grade", grade)
    graph.add_node("rewrite", rewrite)
    graph.add_node("generate", generate)
    graph.add_node("cite_check", cite_check)
    graph.add_node("refuse", refuse)

    graph.add_edge(START, "route")
    graph.add_conditional_edges(
        "route", after_route, {"retrieve": "retrieve", "refuse": "refuse"}
    )
    graph.add_edge("retrieve", "grade")
    graph.add_conditional_edges(
        "grade",
        after_grade,
        {"generate": "generate", "rewrite": "rewrite", "refuse": "refuse"},
    )
    graph.add_edge("rewrite", "retrieve")
    graph.add_edge("generate", "cite_check")
    graph.add_conditional_edges(
        "cite_check", after_cite, {"end": END, "refuse": "refuse"}
    )
    graph.add_edge("refuse", END)
    return graph.compile()
