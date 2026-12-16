"""Local multilingual embeddings with the pinned bge-m3 model (design D13)."""

from __future__ import annotations

import functools
import os

import numpy as np

from tastyai.data import settings as S


@functools.lru_cache(maxsize=1)
def _model():
    import torch
    from sentence_transformers import SentenceTransformer

    device = os.environ.get("TASTYAI_EMBED_DEVICE") or ("mps" if torch.backends.mps.is_available() else "cpu")
    kwargs = {"revision": S.EMBEDDING_MODEL_REVISION, "device": device}
    try:  # the pinned revision never changes, so skip network checks once it is cached
        return SentenceTransformer(S.EMBEDDING_MODEL, local_files_only=True, **kwargs)
    except OSError:
        return SentenceTransformer(S.EMBEDDING_MODEL, **kwargs)


def embed(texts: list[str], batch_size: int = 64, show_progress: bool = False) -> np.ndarray:
    """L2-normalized float32 vectors, one row per text (cosine = dot product)."""
    if not texts:
        return np.zeros((0, S.EMBEDDING_DIM), dtype=np.float32)
    vecs = _model().encode(
        texts,
        batch_size=batch_size,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=show_progress,
    )
    return vecs.astype(np.float32)
