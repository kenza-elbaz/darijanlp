"""Hybrid retrieval: BM25 (lexical) + dense embeddings, fused with RRF.

* BM25 is robust for exact administrative terms (e.g. "جواز السفر البيومتري")
  once the query has been rewritten into MSA, and needs no external service.
* Dense embeddings capture paraphrases and cross-lingual similarity (a French
  or Darija query vs an MSA document) that lexical matching misses.
* Reciprocal Rank Fusion (Cormack et al., 2009) combines the two rankings
  without having to calibrate their very different score scales:
      RRF(d) = sum_r 1 / (k + rank_r(d)),  k = 60.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
from rank_bm25 import BM25Okapi

from .corpus import Procedure
from .normalize import tokenize

log = logging.getLogger(__name__)


@dataclass
class Hit:
    procedure: Procedure
    score: float          # fused score (or single-retriever score)
    bm25: float = 0.0
    dense: float = 0.0    # cosine similarity
    rank_bm25: int | None = None
    rank_dense: int | None = None


class HybridRetriever:
    def __init__(
        self,
        procedures: list[Procedure],
        embeddings: np.ndarray | None = None,
        embed_query: Callable[[str], np.ndarray | None] | None = None,
        rrf_k: int = 60,
    ):
        self.procedures = procedures
        self.rrf_k = rrf_k
        self._bm25 = BM25Okapi([tokenize(p.index_text()) for p in procedures]) if procedures else None
        self.embeddings = None
        if embeddings is not None and len(embeddings) == len(procedures):
            norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
            self.embeddings = embeddings / np.clip(norms, 1e-9, None)
        elif embeddings is not None:
            log.warning("Embeddings/corpus size mismatch: dense retrieval disabled")
        self.embed_query = embed_query
        self.last_dense_failed = False

    @property
    def dense_available(self) -> bool:
        return self.embeddings is not None and self.embed_query is not None

    def bm25_scores(self, queries: list[str]) -> np.ndarray:
        tokens = [t for q in queries for t in tokenize(q)]
        if not tokens or self._bm25 is None:
            return np.zeros(len(self.procedures))
        return np.asarray(self._bm25.get_scores(tokens))

    def dense_scores(self, query: str) -> np.ndarray | None:
        self.last_dense_failed = False
        if not self.dense_available:
            return None
        try:
            q = self.embed_query(query)
        except Exception as exc:  # network / quota error -> degrade to BM25
            log.warning("Query embedding failed (%s): BM25 only", str(exc)[:120])
            self.last_dense_failed = True
            return None
        if q is None:
            return None
        q = q / max(np.linalg.norm(q), 1e-9)
        return self.embeddings @ q

    def search(self, queries: list[str], dense_query: str | None = None,
               k: int = 4, mode: str = "hybrid") -> list[Hit]:
        """queries: lexical query variants (original, MSA rewrite, expansions).
        dense_query: text embedded for dense search (defaults to queries[0])."""
        if not self.procedures:
            return []
        n = len(self.procedures)
        bm25 = self.bm25_scores(queries) if mode in ("bm25", "hybrid") else np.zeros(n)
        dense = None
        if mode in ("dense", "hybrid"):
            dense = self.dense_scores(dense_query or queries[0])
        if mode == "dense" and dense is None:
            mode = "bm25"
            bm25 = self.bm25_scores(queries)

        order_bm25 = np.argsort(-bm25)
        rank_bm25 = np.empty(n, dtype=int)
        rank_bm25[order_bm25] = np.arange(1, n + 1)
        if dense is not None:
            order_dense = np.argsort(-dense)
            rank_dense = np.empty(n, dtype=int)
            rank_dense[order_dense] = np.arange(1, n + 1)

        if mode == "bm25" or dense is None:
            fused = bm25
        elif mode == "dense":
            fused = dense
        else:
            fused = 1.0 / (self.rrf_k + rank_bm25)
            fused = fused + 1.0 / (self.rrf_k + rank_dense)
            # documents with no lexical overlap at all should not gain from BM25 rank
            fused = np.where(bm25 > 0, fused, 1.0 / (self.rrf_k + rank_dense))

        top = np.argsort(-fused)[:k]
        return [
            Hit(
                procedure=self.procedures[i],
                score=float(fused[i]),
                bm25=float(bm25[i]),
                dense=float(dense[i]) if dense is not None else 0.0,
                rank_bm25=int(rank_bm25[i]),
                rank_dense=int(rank_dense[i]) if dense is not None else None,
            )
            for i in top
        ]


def load_embeddings(path: Path) -> np.ndarray | None:
    p = Path(path)
    return np.load(p) if p.exists() else None
