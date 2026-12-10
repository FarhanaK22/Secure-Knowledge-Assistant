"""LangGraph agent behaviour with a scripted LLM and fake rerank scores."""

import pytest

from ska.agent import prompts
from ska.agent.graph import build_graph, check_citations, initial_state
from ska.config import REFUSAL_MESSAGE
from ska.models import Chunk, RetrievedChunk
from tests.conftest import FakeLLM

LEAVE_Q = "How many unused annual leave days can be carried over until 31 March?"
GIBBERISH_Q = "zzzz qqqq xxxx"


def run(graph, principal, question):
    return graph.invoke(
        initial_state(question), config={"configurable": {"principal": principal}}
    )


@pytest.fixture()
def graph_for(retriever, settings):
    def _graph(llm):
        return build_graph(retriever, llm, settings)

    return _graph


def test_answers_with_citation_and_metadata(graph_for, hr):
    llm = FakeLLM(answer="Employees receive 24 days of annual leave [S1].")
    result = run(graph_for(llm), hr, LEAVE_Q)
    assert result["status"] == "answered"
    assert "[hr-leave-policy § Annual Leave]" in result["answer"]
    (citation,) = result["citations"]
    assert citation["doc_id"] == "hr-leave-policy" and citation["section_id"] == "annual-leave"
    assert (citation["version"], citation["date"]) == ("2.0", "2026-01-15")
    assert llm.count(prompts.REWRITE_SYSTEM) == 0


def test_out_of_scope_is_refused_without_retrieval(graph_for, hr):
    llm = FakeLLM(route="OUT_OF_SCOPE")
    result = run(graph_for(llm), hr, "hello there")
    assert result["status"] == "refused" and result["answer"] == REFUSAL_MESSAGE
    assert llm.count(prompts.ANSWER_SYSTEM) == 0
    assert "retrieved" not in result


def test_trivial_input_never_reaches_the_llm(graph_for, hr):
    llm = FakeLLM()
    result = run(graph_for(llm), hr, "??")
    assert result["status"] == "refused"
    assert llm.calls == []


def test_query_is_rewritten_exactly_once_then_answers(graph_for, hr):
    # First query matches nothing; the rewrite uses policy vocabulary.
    llm = FakeLLM(rewrite="annual leave days paid", answer="24 days [S1]")
    result = run(graph_for(llm), hr, "zzzz vacation qqqq")
    assert llm.count(prompts.REWRITE_SYSTEM) == 1
    assert result["rewrites"] == 1
    assert result["query"] == "annual leave days paid"
    assert result["status"] == "answered"


def test_refuses_after_single_rewrite_when_nothing_relevant(graph_for, hr):
    llm = FakeLLM(rewrite="qqqq wwww")
    result = run(graph_for(llm), hr, GIBBERISH_Q)
    assert llm.count(prompts.REWRITE_SYSTEM) == 1  # never more than once
    assert llm.count(prompts.ANSWER_SYSTEM) == 0
    assert result["status"] == "refused" and result["answer"] == REFUSAL_MESSAGE
    assert result["citations"] == []


def test_borderline_score_defers_to_llm_grader(graph_for, hr):
    # "annual" matches 1 of 4 query terms: score 0.25, between low and high.
    question = "annual alpha beta gamma"
    yes = run(graph_for(FakeLLM(grade="YES")), hr, question)
    assert yes["relevant"] is True and yes["status"] == "answered"

    no_llm = FakeLLM(grade="NO", rewrite=question)
    no = run(graph_for(no_llm), hr, question)
    assert no["status"] == "refused"
    assert no_llm.count(prompts.GRADE_SYSTEM) == 2  # before and after the rewrite


def test_restricted_question_refused_like_an_unanswerable_one(graph_for, finance):
    restricted = run(
        graph_for(FakeLLM(grade="NO")), finance, "What is the Band C salary range?"
    )
    unanswerable = run(graph_for(FakeLLM(grade="NO")), finance, GIBBERISH_Q)
    for result in (restricted, unanswerable):
        assert result["status"] == "refused"
        assert result["answer"] == REFUSAL_MESSAGE
        assert result["citations"] == []


def test_llm_never_sees_other_teams_content(graph_for, finance):
    llm = FakeLLM()
    run(
        graph_for(llm),
        finance,
        "How many days of annual leave and what is the Band C salary range?",
    )
    seen = llm.all_text()
    assert "24 days" not in seen and "130,000" not in seen


def test_invalid_citation_label_is_refused(graph_for, hr):
    result = run(graph_for(FakeLLM(answer="24 days [S9]")), hr, LEAVE_Q)
    assert result["status"] == "refused" and result["answer"] == REFUSAL_MESSAGE


def test_uncited_answer_is_refused(graph_for, hr):
    result = run(graph_for(FakeLLM(answer="24 days.")), hr, LEAVE_Q)
    assert result["status"] == "refused"


def test_uncited_answer_is_repaired_once(graph_for, hr):
    llm = FakeLLM(answer="24 days", cited="24 days [S1]")
    result = run(graph_for(llm), hr, LEAVE_Q)
    assert result["status"] == "answered" and result["citations"]
    assert llm.count(prompts.CITE_SYSTEM) == 1


@pytest.mark.parametrize(
    "draft",
    ["I don't know", REFUSAL_MESSAGE],
    ids=["short_refusal", "full_refusal"],
)
def test_model_saying_i_dont_know_is_refused(graph_for, hr, draft):
    result = run(graph_for(FakeLLM(answer=draft)), hr, LEAVE_Q)
    assert result["status"] == "refused" and result["answer"] == REFUSAL_MESSAGE


def test_answer_prompt_expects_full_refusal_sentence():
    assert REFUSAL_MESSAGE in prompts.ANSWER_SYSTEM


# -- check_citations unit tests ---------------------------------------------


def _ctx(n: int) -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            chunk=Chunk(
                chunk_id=f"D#{i}",
                doc_id=f"D-{i}",
                doc_title=f"Doc {i}",
                section_id=f"s{i}",
                section_title=f"Section {i}",
                section_path=f"Section {i}",
                text="t",
                team="general",
                version="1",
                date="2026-01-01",
            ),
            score=0.9,
        )
        for i in range(1, n + 1)
    ]


def test_check_citations_dedupes_and_renders():
    text, cites = check_citations("A [S1]. B [S2, S1]. C [S1][S2].", _ctx(2))
    assert [c["doc_id"] for c in cites] == ["D-1", "D-2"]
    assert "[D-1 § Section 1]" in text and "[S1]" not in text


def test_check_citations_keeps_ordinary_brackets():
    text, _ = check_citations("See [note] here [S1].", _ctx(1))
    assert "[note]" in text


def test_check_citations_rejects_out_of_range():
    assert check_citations("x [S1][S3]", _ctx(2)) is None
    assert check_citations("x [S0]", _ctx(2)) is None
