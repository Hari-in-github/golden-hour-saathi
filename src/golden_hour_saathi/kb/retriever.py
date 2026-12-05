from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

CORPUS_PATH = Path(__file__).parent / "corpus" / "guidelines.json"


class KnowledgeEntry(BaseModel):
    id: str
    category: str
    source_title: str
    section: str
    citation: str
    title: str
    content: str
    keywords: list[str]


class RetrievalHit(BaseModel):
    entry: KnowledgeEntry
    score: float


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9.\-]+", text.lower()))


class KnowledgeRetriever:
    """Local grounded retriever over official PM-RAHAT, Good Samaritan, MoRTH, and first-aid corpus.

    Every returned entry preserves its exact source citation so agents never emit uncited policy claims.
    """

    def __init__(self, corpus_path: Path = CORPUS_PATH) -> None:
        raw = json.loads(corpus_path.read_text(encoding="utf-8"))
        self.entries: list[KnowledgeEntry] = [KnowledgeEntry(**item) for item in raw]

    def search(
        self,
        query: str,
        category: str | None = None,
        top_k: int = 3,
    ) -> list[RetrievalHit]:
        q_lower = query.lower()
        q_tokens = _tokenize(q_lower)

        hits: list[RetrievalHit] = []
        for entry in self.entries:
            if category and entry.category != category:
                continue
            score = 0.0
            for kw in entry.keywords:
                if kw in q_lower:
                    score += 3.0
            text_tokens = _tokenize(f"{entry.title} {entry.content} {entry.section}")
            overlap = q_tokens & text_tokens
            score += float(len(overlap))
            if score > 0:
                hits.append(RetrievalHit(entry=entry, score=score))

        hits.sort(key=lambda h: h.score, reverse=True)
        if not hits and category:
            # Fallback to category entries if keyword overlap was sparse
            return [
                RetrievalHit(entry=e, score=0.5)
                for e in self.entries
                if e.category == category
            ][:top_k]
        return hits[:top_k]

    def get_by_id(self, entry_id: str) -> KnowledgeEntry | None:
        for entry in self.entries:
            if entry.id == entry_id:
                return entry
        return None


@lru_cache(maxsize=1)
def get_retriever() -> KnowledgeRetriever:
    return KnowledgeRetriever()
