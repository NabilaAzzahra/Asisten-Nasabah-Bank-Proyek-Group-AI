"""Hybrid retrieval: metadata pre-filter, dense + BM25, reciprocal rank fusion.

The retrieval gate is a dense-similarity threshold on the best candidate. It is
the cheap, deterministic half of the out-of-scope defence; the prompt is the
other half.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from .config import Settings
from .embeddings import Embedder
from .repo import Repository

FILTER_KEYS = ("slug", "product", "code", "category", "status")

_TOKEN_RE = re.compile(r"[0-9a-zA-Z]+")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _matches(metadata: dict[str, str], filters: dict[str, str]) -> bool:
    return all(metadata.get(key) == value for key, value in filters.items())


def find_mentioned_slugs(
    query: str, product_names: list[tuple[str, str]]
) -> list[str]:
    """Return slugs whose full product name appears in the query.

    `product_names` must be sorted longest-first. Longer matches claim their
    character span first, so "Tabungan Nusantara Prima" does not also register
    as "Tabungan Nusantara". Separate, non-overlapping mentions both count.
    """
    haystack = query.lower()
    claimed: list[tuple[int, int]] = []
    slugs: list[str] = []

    for name, slug in product_names:
        needle = name.lower()
        start = 0
        while True:
            index = haystack.find(needle, start)
            if index == -1:
                break
            span = (index, index + len(needle))
            overlaps = any(
                span[0] < end and start_ < span[1] for start_, end in claimed
            )
            if not overlaps:
                claimed.append(span)
                if slug not in slugs:
                    slugs.append(slug)
            start = index + 1

    return slugs


SECTION_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Biaya", ("biaya", "fee", "iuran", "administrasi", "denda", "penalti")),
    (
        "Syarat & Ketentuan",
        ("syarat", "persyaratan", "dokumen", "eligib", "usia", "penghasilan"),
    ),
    ("Simulasi", ("simulasi", "angsuran", "cicilan", "hitung")),
    ("Cara Pengajuan", ("cara", "ajukan", "pengajuan", "membuka rekening")),
    ("Fitur", ("bunga", "suku", "rate", "manfaat", "limit", "tenor")),
)


def _has_keyword(text: str, keyword: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", text) is not None


def preferred_sections(query: str) -> tuple[str, ...]:
    """Section preference for comparison questions.

    "Apa bedanya X dan Y" has no explicit section keyword, so it defaults to
    Fitur + Biaya: the two sections a product comparison actually needs.
    Matching is word-boundary aware so "tabungan" does not trigger "bunga".
    """
    lowered = query.lower()
    for section, keywords in SECTION_HINTS:
        if any(_has_keyword(lowered, keyword) for keyword in keywords):
            return (section,)
    return ("Fitur", "Biaya")


@dataclass
class ScoredChunk:
    id: str
    text: str
    metadata: dict[str, str]
    dense_similarity: float | None = None
    bm25_score: float = 0.0
    rrf_score: float = 0.0


@dataclass
class RetrievalResult:
    query: str
    chunks: list[ScoredChunk]
    gate_passed: bool
    best_dense_similarity: float
    filters: dict[str, str] = field(default_factory=dict)
    mentioned_products: list[str] = field(default_factory=list)

    @property
    def ids(self) -> list[str]:
        return [chunk.id for chunk in self.chunks]


class Retriever:
    def __init__(
        self, settings: Settings, repo: Repository, embedder: Embedder
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = embedder
        self.reload()

    def reload(self) -> None:
        """Rebuild the in-process chunk and BM25 caches from the repository.

        Build into locals and swap at the end: a failure part-way leaves the
        previous caches intact, so health can detect the stale count.
        """
        from rank_bm25 import BM25Okapi

        chunks = self.repo.list_chunks()
        by_id = {chunk["id"]: chunk for chunk in chunks}
        bm25 = (
            BM25Okapi([tokenize(chunk["bm25_text"]) for chunk in chunks])
            if chunks
            else None
        )

        names: set[tuple[str, str]] = set()
        for chunk in chunks:
            metadata = chunk["metadata"]
            names.add((metadata["product"], metadata["slug"]))
            for alias in (metadata.get("aliases") or "").split(","):
                alias = alias.strip()
                if alias:
                    names.add((alias, metadata["slug"]))
        product_names = sorted(names, key=lambda item: len(item[0]), reverse=True)

        self._chunks = chunks
        self._by_id = by_id
        self._bm25 = bm25
        self._product_names = product_names

    @property
    def chunk_count(self) -> int:
        return len(self._chunks)

    def search(
        self,
        query: str,
        filters: dict[str, str] | None = None,
        top_k: int | None = None,
    ) -> RetrievalResult:
        filters = {key: value for key, value in (filters or {}).items() if value}
        unknown = set(filters) - set(FILTER_KEYS)
        if unknown:
            raise ValueError(f"unsupported filters: {sorted(unknown)}")

        top_k = top_k or self.settings.top_k

        allowed = {
            chunk["id"]
            for chunk in self._chunks
            if _matches(chunk["metadata"], filters)
        }
        if not allowed:
            return RetrievalResult(query, [], False, 0.0, filters)

        dense = self.repo.match_chunks(
            self.embedder.encode_query(query),
            k=min(self.settings.dense_candidates, len(allowed)),
            filters=filters,
        )
        dense = [hit for hit in dense if hit["id"] in allowed]
        dense_by_id = {hit["id"]: hit for hit in dense}

        bm25_scores = self._bm25.get_scores(tokenize(query))
        bm25_ranked = sorted(
            (
                (chunk_id, float(score))
                for chunk_id, score in zip(
                    [chunk["id"] for chunk in self._chunks], bm25_scores
                )
                if chunk_id in allowed and score > 0
            ),
            key=lambda item: item[1],
            reverse=True,
        )[: self.settings.bm25_candidates]

        fused: dict[str, float] = defaultdict(float)
        for rank, hit in enumerate(dense, start=1):
            fused[hit["id"]] += 1.0 / (self.settings.rrf_k + rank)
        for rank, (chunk_id, _) in enumerate(bm25_ranked, start=1):
            fused[chunk_id] += 1.0 / (self.settings.rrf_k + rank)

        mentioned = find_mentioned_slugs(query, self._product_names)
        if mentioned:
            boost = self.settings.product_boost / (self.settings.rrf_k + 1)
            for chunk in self._chunks:
                if chunk["metadata"]["slug"] in mentioned:
                    fused.setdefault(chunk["id"], 0.0)
            for chunk_id in fused:
                if self._by_id[chunk_id]["metadata"]["slug"] in mentioned:
                    fused[chunk_id] += boost

        bm25_by_id = {chunk_id: score for chunk_id, score in bm25_ranked}

        ranked: list[ScoredChunk] = []
        for chunk_id, rrf in fused.items():
            dense_hit = dense_by_id.get(chunk_id)
            source = dense_hit or self._by_id[chunk_id]
            ranked.append(
                ScoredChunk(
                    id=chunk_id,
                    text=source["text"],
                    metadata=source["metadata"],
                    dense_similarity=(
                        dense_hit["similarity"] if dense_hit is not None else None
                    ),
                    bm25_score=bm25_by_id.get(chunk_id, 0.0),
                    rrf_score=rrf,
                )
            )

        ranked.sort(
            key=lambda chunk: (
                -chunk.rrf_score,
                -(chunk.dense_similarity or 0.0),
                chunk.id,
            )
        )

        # Comparison mode: interleave the two mentioned products so neither one
        # takes every slot, preferring the sections the question is about.
        if len(mentioned) >= 2:
            per_product = self.settings.comparison_per_product
            sections = preferred_sections(query)

            by_slug: dict[str, list[ScoredChunk]] = {}
            for chunk in ranked:
                slug = chunk.metadata["slug"]
                if slug in mentioned:
                    by_slug.setdefault(slug, []).append(chunk)

            ordered: dict[str, list[ScoredChunk]] = {}
            for slug in mentioned:
                candidates = by_slug.get(slug, [])
                preferred = [
                    chunk for chunk in candidates if chunk.metadata["section"] in sections
                ]
                rest = [
                    chunk
                    for chunk in candidates
                    if chunk.metadata["section"] not in sections
                ]
                ordered[slug] = preferred + rest

            head: list[ScoredChunk] = []
            for depth in range(per_product):
                for slug in mentioned:
                    candidates = ordered.get(slug, [])
                    if depth < len(candidates) and candidates[depth] not in head:
                        head.append(candidates[depth])
            head_ids = {chunk.id for chunk in head}
            ranked = head + [chunk for chunk in ranked if chunk.id not in head_ids]

        best_dense = max((hit["similarity"] for hit in dense), default=0.0)
        return RetrievalResult(
            query=query,
            chunks=ranked[:top_k],
            gate_passed=best_dense >= self.settings.min_dense_similarity,
            best_dense_similarity=best_dense,
            filters=filters,
            mentioned_products=mentioned,
        )
