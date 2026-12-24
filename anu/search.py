"""A small in-memory BM25 index. Needs no embedding service or extra database."""

import math
import unicodedata
from collections import Counter, defaultdict

STOP = set(
    "a an and are as at be by can do for from get has have how i in is it me my of on "
    "or please show some that the this to want was what when where which who will with "
    "you your find need buy book order".split()
)


# Written without spaces between words: Thai, Lao, Khmer, Japanese and Chinese.
UNSPACED = (
    ("\u0e00", "\u0eff"),
    ("\u1780", "\u17ff"),
    ("\u3040", "\u30ff"),
    ("\u3400", "\u9fff"),
)


def words(text: str):
    """Split into words in any script.

    Python's \\w leaves out vowel signs, which would cut Hindi or Tamil words apart.
    """
    word = ""
    for char in unicodedata.normalize("NFKC", text.lower()):
        if unicodedata.category(char)[0] in "LMN":
            word += char
        elif char not in "\u200c\u200d" and word:  # joiners belong inside a word
            yield word
            word = ""
    if word:
        yield word


def tokenize(text: str) -> list[str]:
    out = []
    for word in words(text):
        if any(low <= word[0] <= high for low, high in UNSPACED):
            out += [word[i : i + 2] for i in range(max(1, len(word) - 1))]
            continue
        if word in STOP:
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        out.append(word)
    return out


class Bm25:
    def __init__(self, texts: list[str], k1: float = 1.4, b: float = 0.7):
        self.postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        docs = [Counter(tokenize(t)) for t in texts]
        average = sum(sum(d.values()) for d in docs) / len(docs) if docs else 1
        for i, doc in enumerate(docs):
            norm = k1 * (1 - b + b * sum(doc.values()) / (average or 1))
            for term, tf in doc.items():
                self.postings[term].append((i, tf * (k1 + 1) / (tf + norm)))
        self.idf = {
            term: math.log(1 + (len(docs) - len(p) + 0.5) / (len(p) + 0.5))
            for term, p in self.postings.items()
        }

    def search(self, query: str, k: int = 10, allowed=None) -> list[tuple[int, float]]:
        scores: dict[int, float] = defaultdict(float)
        for term in set(tokenize(query)):
            for i, weight in self.postings.get(term, ()):
                if allowed is None or i in allowed:
                    scores[i] += self.idf[term] * weight
        return sorted(scores.items(), key=lambda s: (-s[1], s[0]))[:k]
