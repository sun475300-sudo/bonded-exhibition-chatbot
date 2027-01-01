"""질문과 가장 가까운 FAQ를 찾는다.

FAQ마다 등록된 질문과 그 변형을 글자 1~2개 단위로 나누어 평균 벡터를 만들고,
들어온 질문과 비교한다. 띄어쓰기와 문장 부호는 무시하므로 붙여 쓴 질문도 같다.

가장 가까운 FAQ와 충분히 비슷하지 않거나 두 번째 후보와 차이가 작으면
None을 돌려준다. 엉뚱한 답보다 "찾지 못했다"는 안내가 낫기 때문이다.
기준값은 docs/TECHNICAL.md의 분리 측정 결과로 정했다.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

MIN_SCORE = 0.2
MIN_MARGIN = 0.02
_NGRAM_SIZES = (1, 2)
_IGNORED = re.compile(r"[^0-9a-z가-힣]")


def question_key(text: str) -> str:
    """띄어쓰기, 문장 부호, 대소문자 차이를 없앤 비교용 문자열."""
    return _IGNORED.sub("", text.lower())


def _ngrams(text: str) -> Counter:
    marked = f"^{question_key(text)}$"
    return Counter(
        marked[i:i + n] for n in _NGRAM_SIZES for i in range(len(marked) - n + 1)
    )


def _unit(vector: dict[str, float]) -> dict[str, float]:
    norm = math.sqrt(sum(v * v for v in vector.values()))
    return {k: v / norm for k, v in vector.items()} if norm else {}


class QuestionMatcher:
    """(질문, FAQ id) 목록으로 만드는 질문 검색기."""

    def __init__(self, questions: list[tuple[str, str]]):
        grams = [_ngrams(text) for text, _ in questions]
        doc_freq = Counter(g for doc in grams for g in doc)
        total = len(questions) + 1
        self._idf = {g: math.log(total / (n + 1)) + 1 for g, n in doc_freq.items()}
        self._unknown_idf = math.log(total) + 1

        sums: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        for doc, (_, faq_id) in zip(grams, questions):
            for gram, value in _unit(self._weigh(doc)).items():
                sums[faq_id][gram] += value
        self._centroids = {faq_id: _unit(v) for faq_id, v in sums.items()}

    def _weigh(self, grams: Counter) -> dict[str, float]:
        return {
            g: (1 + math.log(n)) * self._idf.get(g, self._unknown_idf)
            for g, n in grams.items()
        }

    def rank(self, query: str) -> list[tuple[str, float]]:
        """(FAQ id, 점수)를 점수가 높은 순서로 돌려준다."""
        if not question_key(query):
            return []
        vector = _unit(self._weigh(_ngrams(query)))
        scores = [
            (faq_id, sum(v * centroid.get(g, 0.0) for g, v in vector.items()))
            for faq_id, centroid in self._centroids.items()
        ]
        return sorted(scores, key=lambda x: x[1], reverse=True)

    def match(self, query: str) -> str | None:
        """확실할 때만 FAQ id를 돌려준다."""
        ranked = self.rank(query)
        if not ranked or ranked[0][1] < MIN_SCORE:
            return None
        if len(ranked) > 1 and ranked[0][1] - ranked[1][1] < MIN_MARGIN:
            return None
        return ranked[0][0]
