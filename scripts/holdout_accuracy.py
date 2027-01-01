"""챗봇이 처음 보는 질문에 얼마나 맞게 답하는지 잰다.

등록된 질문은 그대로 찾아내므로 그 질문으로 재면 항상 100%에 가깝다. 그래서
질문을 5등분해, 재려는 묶음을 챗봇의 자료에서 뺀 상태로 물어본다.

    python scripts/holdout_accuracy.py            # 결과만
    python scripts/holdout_accuracy.py --errors   # 틀린 질문도 표시
"""

import argparse
import copy
import logging
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import chatbot as chatbot_module  # noqa: E402
from src.question_matcher import question_key  # noqa: E402
from src.utils import load_json  # noqa: E402

FOLDS = 5


def load_cases():
    faq = load_json("data/faq.json")["items"]
    variants = load_json("data/question_variants.json")["variants"]
    golden = load_json("data/golden_testset.json")["items"]
    registered = {question_key(i["question"]) for i in faq}
    registered |= {question_key(v["original_question"]) for v in variants}

    def unseen(pairs):
        unique = {question_key(q): (q, faq_id) for q, faq_id in pairs if faq_id}
        return [unique[k] for k in sorted(unique) if k not in registered]

    return {
        "변형 질문": unseen((q, v["faq_id"]) for v in variants for q in v["variants"]),
        "시험지": unseen((i["question"], i.get("expected_faq_id")) for i in golden),
    }


def measure(bot, cases):
    """(질문, 정답 FAQ, 실제로 보여 준 FAQ 목록)을 돌려준다."""
    cases = cases[:]
    random.Random(0).shuffle(cases)
    original = load_json("data/question_variants.json")
    answers = {i["id"]: i["answer"][:40] for i in bot.faq_items}
    results = []
    for fold in range(FOLDS):
        held_out = cases[fold::FOLDS]
        keys = {question_key(q) for q, _ in held_out}
        reduced = copy.deepcopy(original)
        for entry in reduced["variants"]:
            entry["variants"] = [q for q in entry["variants"] if question_key(q) not in keys]
        chatbot_module.load_json = (
            lambda path: reduced if path.endswith("question_variants.json") else load_json(path)
        )
        try:
            bot.rebuild_question_index()
        finally:
            chatbot_module.load_json = load_json
        for question, expected in held_out:
            text = bot.process_query(question)
            results.append((question, expected, [i for i, a in answers.items() if a in text]))
    bot.rebuild_question_index()
    return results


def summarize(results):
    total = len(results)
    correct = sum(expected in shown for _, expected, shown in results)
    wrong = sum(bool(shown) and expected not in shown for _, expected, shown in results)
    return {"total": total, "correct": correct, "wrong": wrong, "no_answer": total - correct - wrong}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--errors", action="store_true", help="틀린 질문을 함께 표시")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    bot = chatbot_module.BondedExhibitionChatbot()
    print(f"벡터 검색: {'켜짐' if bot.vector_search_enabled else '꺼짐'}, LLM: {'켜짐' if bot.llm_enabled else '꺼짐'}")
    for name, cases in load_cases().items():
        results = measure(bot, cases)
        s = summarize(results)
        print(
            f"{name} {s['total']}개: 맞음 {s['correct'] / s['total']:.1%}, "
            f"다른 답 {s['wrong'] / s['total']:.1%}, 답하지 않음 {s['no_answer'] / s['total']:.1%}"
        )
        if args.errors:
            for question, expected, shown in results:
                if expected not in shown:
                    print(f"  {question} (정답 {expected}, 표시 {','.join(shown) or '없음'})")


if __name__ == "__main__":
    main()
