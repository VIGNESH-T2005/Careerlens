"""Test doubles shared by several test modules."""

import re
import zlib

import numpy as np


class FakeModel:
    """Offline stand-in for SentenceTransformer: hashed bag-of-words vectors."""

    DIMS = 256

    def encode(self, texts, normalize_embeddings=True, **kwargs):
        vectors = np.zeros((len(texts), self.DIMS), dtype=np.float32)
        for i, text in enumerate(texts):
            for word in re.findall(r"[a-z0-9\.\+#]+", text.lower()):
                vectors[i, zlib.crc32(word.encode()) % self.DIMS] += 1.0
        if normalize_embeddings:
            norms = np.linalg.norm(vectors, axis=1, keepdims=True)
            vectors = vectors / np.where(norms == 0, 1, norms)
        return vectors
