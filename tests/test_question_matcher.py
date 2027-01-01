"""질문 찾기와 분리 측정 시험."""

import pytest

from scripts.holdout_accuracy import load_cases, measure, summarize
from src.chatbot import BondedExhibitionChatbot
from src.question_matcher import QuestionMatcher, question_key
from src.utils import load_json


@pytest.fixture(scope="module")
def bot():
    chatbot = BondedExhibitionChatbot()
    chatbot.vector_search_enabled = False
    chatbot.llm_enabled = False
    return chatbot


def test_spacing_and_punctuation_are_ignored(bot):
    question = next(i for i in bot.faq_items if i["id"] == "B")["question"]
    assert question_key(question) == question_key(question.replace(" ", "").rstrip("?"))
    assert bot.find_matching_faq(question.replace(" ", ""), "GENERAL")["id"] == "B"


@pytest.mark.parametrize(
    "query", ["오늘 날씨 어때?", "비트코인 시세 알려줘", "로또 번호 추천", "???", ""]
)
def test_unrelated_question_is_not_answered(bot, query):
    assert bot.find_matching_faq(query, "GENERAL") is None


def test_ambiguous_question_is_not_answered():
    matcher = QuestionMatcher([("견본품 반출 신고", "A"), ("견본품 반출 허가", "B")])
    assert matcher.match("견본품 반출") is None
    assert matcher.match("견본품 반출 신고 방법") == "A"


def test_golden_testset_is_not_used_as_answers(bot):
    """시험지를 답변 자료로 읽으면 정확도가 항상 100%로 나온다."""
    registered = {question_key(i["question"]) for i in bot.faq_items}
    for entry in load_json("data/question_variants.json")["variants"]:
        registered |= {question_key(q) for q in [entry["original_question"], *entry["variants"]]}
    assert set(bot.query_aliases) == registered


def test_edited_faq_is_used_immediately():
    chatbot = BondedExhibitionChatbot()
    question = chatbot.faq_items[0]["question"]
    chatbot.faq_items = [{**chatbot.faq_items[0], "answer": "바뀐 답변"}, *chatbot.faq_items[1:]]
    chatbot.rebuild_question_index()
    assert chatbot.find_matching_faq(question, "GENERAL")["answer"] == "바뀐 답변"


def test_holdout_accuracy_does_not_regress(bot):
    """처음 보는 질문으로 잰 값. 2027-01-01 측정값(맞음 90%, 다른 답 8%)보다 조금 낮게 둔다."""
    result = summarize(measure(bot, load_cases()["시험지"]))
    assert result["correct"] / result["total"] >= 0.85
    assert result["wrong"] / result["total"] <= 0.12
