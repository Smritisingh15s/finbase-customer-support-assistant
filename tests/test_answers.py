"""Retrieval, answer checks, citations and follow-ups."""
import pytest

from app.services.guardrails import renumber, split_citations, unsupported_numbers
from app.services.llm_service import Draft, LLMError
from app.services.memory import ConversationMemory, needs_context
from app.services.rag_pipeline import RagPipeline
from app.services.retriever import Retriever, detect_categories
from conftest import FakeLLM


@pytest.mark.parametrize("question, source", [
    ("What is the minimum fixed deposit amount?", "sample_1.pdf"),
    ("How long does reversal of a failed UPI payment take?", "sample_2.pdf"),
    ("What is the Neo credit card cashback?", "sample_3.pdf"),
    ("Is the savings account zero balance?", "sample_4.pdf"),
    ("What is the personal loan foreclosure charge?", "sample_5.pdf"),
    ("Which documents are accepted for KYC?", "sample_6.pdf"),
])
def test_best_passage_comes_from_the_right_document(retriever, question, source):
    result = retriever.retrieve(question)
    assert result.sufficient and result.passages[0].source == source


def test_off_topic_question_is_not_answered(retriever):
    llm = FakeLLM()
    answer = RagPipeline(retriever, llm, ConversationMemory(4)).ask("Best pasta recipe?")
    assert answer.status == "not_found" and not answer.sources and not llm.calls


def test_filter_mode_ignores_questions_about_two_products(store, settings):
    filtered = Retriever(store, settings.model_copy(update={"category_mode": "filter", "top_k": 8}))
    one = filtered.retrieve("credit card interest")
    assert {p.category for p in one.passages} == {"credit_cards"}
    assert detect_categories("UPI limit and loan fee") == {"payments_upi", "personal_loans"}
    two = filtered.retrieve("UPI limit and personal loan processing fee")
    assert {"payments_upi", "personal_loans"} <= {p.category for p in two.passages}


def test_question_about_two_products_gets_passages_for_both(retriever):
    found = retriever.retrieve("What is the minimum fixed deposit, and the personal loan foreclosure charge?")
    sources = [p.source for p in found.passages]
    assert sources.count("sample_1.pdf") == sources.count("sample_5.pdf") == 2


def find(retriever, question, text):
    """1-based number of the passage that holds `text`."""
    passages = retriever.retrieve(question).passages
    return next(n for n, p in enumerate(passages, 1) if text in p.text)


QUESTION = "What is the personal loan foreclosure charge?"


def test_citations_come_from_the_index(retriever):
    n = find(retriever, QUESTION, "3% of the outstanding")
    llm = FakeLLM(Draft(answerable=True, used_passages=[n, 99],
                        answer=f"Before 24 months it is 3% plus 18% GST [{n}]. See also [99]."))
    answer = RagPipeline(retriever, llm, ConversationMemory(4)).ask(QUESTION)
    assert answer.status == "answered"
    assert answer.text == "Before 24 months it is 3% plus 18% GST [1]. See also."
    assert [(s.source, s.page) for s in answer.sources] == [("sample_5.pdf", 3)]


def test_wrong_figure_is_sent_back_and_corrected(retriever):
    n = find(retriever, QUESTION, "3% of the outstanding")
    llm = FakeLLM(
        Draft(answerable=True, answer=f"The charge is 3.49% [{n}].", used_passages=[n]),
        Draft(answerable=True, answer=f"The charge is 3% [{n}].", used_passages=[n]),
    )
    answer = RagPipeline(retriever, llm, ConversationMemory(4)).ask(QUESTION)
    assert answer.status == "answered" and "3% [1]" in answer.text
    assert "3.49" in llm.calls[1][2]


def test_answer_is_withheld_when_figures_stay_wrong(retriever):
    bad = Draft(answerable=True, answer="The charge is 7% [1].", used_passages=[1])
    answer = RagPipeline(retriever, FakeLLM(bad, bad), ConversationMemory(4)).ask(QUESTION)
    assert answer.status == "unverified" and "7%" not in answer.text


def test_model_can_say_the_answer_is_missing(retriever):
    llm = FakeLLM(Draft(answerable=False, answer="Home loans are not covered."))
    answer = RagPipeline(retriever, llm, ConversationMemory(4)).ask("Is there a 30-year home loan?")
    assert answer.status == "not_found" and not answer.sources


def test_figure_must_be_in_the_cited_passage_not_just_any(retriever):
    passages = retriever.retrieve(QUESTION).passages
    fee = next(p for p in passages if "3% of the outstanding" in p.text)
    other = next(p for p in passages if "3% of the outstanding" not in p.text)
    assert not unsupported_numbers("3% [1]", QUESTION, [fee])
    assert unsupported_numbers("999 [1]", QUESTION, [other]) == {"999"}


def test_a_period_does_not_vouch_for_a_percentage(retriever):
    fee = next(p for p in retriever.retrieve(QUESTION).passages if "CIBIL" in p.text)
    asked = "What if I close my loan in 18 months?"
    assert unsupported_numbers("18% GST applies [1]", asked, [fee]) == {"18%"}
    assert not unsupported_numbers("Within 18 months it applies [1]", asked, [fee])


def test_citations_are_renumbered_in_reading_order():
    text, cited = renumber(split_citations("A [3, 1]. B [3]."), ["p1", "p2", "p3"], [])
    assert text == "A [1][2]. B [1]." and cited == ["p3", "p1"]


def test_follow_up_is_resolved_and_searched_again(retriever):
    first = "What is the interest rate for a 1-year fixed deposit?"
    n1 = find(retriever, first, "7.50%")
    n2 = find(retriever, f"{first} What about senior citizens?", "8.00%")
    llm = FakeLLM(
        Draft(answerable=True, answer=f"7.50% p.a. [{n1}]", used_passages=[n1]),
        Draft(answerable=True, answer=f"8.00% p.a. [{n2}]", used_passages=[n2]),
    )
    pipeline = RagPipeline(retriever, llm, ConversationMemory(4))
    pipeline.ask(first, "s1")
    second = pipeline.ask("What about senior citizens?", "s1")
    assert second.status == "answered" and "8.00%" in second.text
    assert llm.calls[1][0].startswith(first)


def test_conversations_do_not_mix(retriever):
    llm = FakeLLM(*[Draft(answerable=False, answer="No.")] * 2)
    pipeline = RagPipeline(retriever, llm, ConversationMemory(4))
    pipeline.ask(QUESTION, "s1")
    pipeline.ask("What about senior citizens and fixed deposit rates?", "s2")
    assert not llm.rewrites


def test_follow_up_still_works_when_rewriting_fails(retriever):
    class Broken(FakeLLM):
        def rewrite(self, question, history):
            raise LLMError("down")

    llm = Broken(*[Draft(answerable=False, answer="No.")] * 2)
    pipeline = RagPipeline(retriever, llm, ConversationMemory(4))
    pipeline.ask(QUESTION, "s1")
    pipeline.ask("And after 24 months?", "s1")
    assert llm.calls[1][0] == f"{QUESTION} And after 24 months?"


def test_context_is_used_only_when_needed():
    assert needs_context("What about senior citizens?")
    assert needs_context("Is there a penalty for closing early?")
    assert not needs_context("What is the UPI daily limit?")
