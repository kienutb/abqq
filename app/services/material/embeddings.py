"""Shared Gemini Embedding & FAISS vector utilities for Material RAG and Duplicate Detection."""

import asyncio
from typing import List, Optional, Tuple

from app.core.llm_client import (
    embed_content_with_fallback,
    get_role_config,
    resolve_api_key,
)
from app.core.logging import get_logger

logger = get_logger(__name__)


def is_faiss_available() -> bool:
    """Kiểm tra thư viện faiss-cpu và numpy có khả dụng trong môi trường hiện tại không."""
    try:
        import faiss  # noqa: F401
        import numpy  # noqa: F401
        return True
    except Exception:
        return False


def get_embedding_model_chain() -> Tuple[List[str], int]:
    """Lấy danh sách model embedding ưu tiên và số chiều từ config/models.yaml."""
    cfg = get_role_config("embedding")
    primary = str(cfg.get("model") or "gemini-embedding-2").strip()
    fallbacks = [str(m).strip() for m in (cfg.get("fallback_models") or ["gemini-embedding-001"]) if str(m).strip()]
    dim = int(cfg.get("dim") or 3072)

    chain: List[str] = []
    for m in [primary] + fallbacks:
        if m and m not in chain:
            chain.append(m)
    return chain, dim


def embed_texts_sync(
    texts: List[str],
    task_type: Optional[str] = None,
    batch_size: int = 32,
) -> Optional[List[List[float]]]:
    """Tính embedding vector thực tế bằng Gemini Embedding API (gemini-embedding-2 -> gemini-embedding-001).

    Trả về None nếu thiếu GEMINI_API_KEY hoặc toàn bộ chuỗi model thất bại (để caller fallback BM25/TF-IDF).
    """
    if not texts:
        return []

    api_key = resolve_api_key()
    if not api_key:
        return None

    from google.genai import types

    models_chain, dim = get_embedding_model_chain()
    cleaned_texts = [(t or "").strip() or " " for t in texts]

    try:
        all_vectors: List[List[float]] = []
        for start in range(0, len(cleaned_texts), max(1, batch_size)):
            batch = cleaned_texts[start : start + max(1, batch_size)]
            batch_contents = [
                types.Content(parts=[types.Part.from_text(text=text)])
                for text in batch
            ]
            cfg_kwargs = {"output_dimensionality": dim}
            if task_type:
                cfg_kwargs["task_type"] = task_type
            resp, _used_model = embed_content_with_fallback(
                contents=batch_contents,
                models_chain=models_chain,
                config=types.EmbedContentConfig(**cfg_kwargs),
                timeout_ms=30000,
            )
            embeddings = getattr(resp, "embeddings", None) or []
            if len(embeddings) != len(batch):
                raise ValueError(f"Số vector trả về ({len(embeddings)}) không khớp batch ({len(batch)}).")
            for emb in embeddings:
                vals = list(getattr(emb, "values", None) or [])
                if not vals:
                    raise ValueError("Vector embedding rỗng.")
                all_vectors.append([float(x) for x in vals])
        return all_vectors
    except Exception as exc:
        logger.warning("Gemini embedding thất bại trên toàn bộ pool/model: %s", str(exc)[:200])
        return None


async def embed_texts_async(
    texts: List[str],
    task_type: Optional[str] = None,
    batch_size: int = 32,
) -> Optional[List[List[float]]]:
    """Phiên bản bất đồng bộ gọi embed_texts_sync qua asyncio.to_thread."""
    if not texts:
        return []
    return await asyncio.to_thread(embed_texts_sync, texts, task_type, batch_size)
