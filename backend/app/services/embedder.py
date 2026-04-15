"""Lightweight local embeddings based on deterministic token hashing."""

from __future__ import annotations

import hashlib
import math
import re

from backend.app.config import EMBED_MODEL


class EmbedderService:
    def __init__(self, dimension: int = 384) -> None:
        self.dimension = dimension
        self.model_name = EMBED_MODEL

    def _vectorize(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        tokens = re.findall(r"[a-z0-9']+", text.lower())
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
            index = int(digest, 16) % self.dimension
            vector[index] += 1.0

        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector
        return [value / norm for value in vector]

    def embed(self, text: str) -> list[float]:
        return self._vectorize(text)

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self._vectorize(text) for text in texts]


embedder_service = EmbedderService()
