"""Sentence-transformers wrapper.

The model name and vector dimension are recorded in the index metadata. A
mismatch at load time fails loudly instead of silently degrading retrieval.
"""

from __future__ import annotations

from typing import Sequence

E5_PASSAGE_PREFIX = "passage: "
E5_QUERY_PREFIX = "query: "


class Embedder:
    def __init__(self, model_name: str, device: str = "cpu") -> None:
        self.model_name = model_name
        self.device = device
        self._model = None
        is_e5 = "e5" in model_name.lower()
        self.passage_prefix = E5_PASSAGE_PREFIX if is_e5 else ""
        self.query_prefix = E5_QUERY_PREFIX if is_e5 else ""

    @property
    def model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name, device=self.device)
        return self._model

    @property
    def dimension(self) -> int:
        return int(self.model.get_sentence_embedding_dimension())

    def encode_passages(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = self.model.encode(
            [self.passage_prefix + text for text in texts],
            batch_size=32,
            normalize_embeddings=True,
            show_progress_bar=len(texts) > 64,
            convert_to_numpy=True,
        )
        return vectors.tolist()

    def encode_query(self, text: str) -> list[float]:
        vector = self.model.encode(
            [self.query_prefix + text],
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return vector[0].tolist()
