"""Retrieval-augmented generation: chunking, embeddings and tenant-scoped vector search.

Embeddings come from OpenAI (`text-embedding-3-small`, reduced to RELAYOPS_EMBEDDING_DIM dimensions)
when a key is configured, otherwise from a local feature-hashing embedder (word unigrams+bigrams,
signed hashing, L2-normalised). The local embedder is genuinely functional for lexical retrieval and
needs no network. Chunks remember which embedder produced them; search only compares like with like.
On PostgreSQL the cosine-distance ranking runs inside pgvector (`<=>` with an HNSW index).
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy import Float, bindparam, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .models import Document, DocumentChunk
from .providers import use_simulator

LOCAL_EMBEDDER = "local-hash-v1"
_WORD = re.compile(r"[a-z0-9]+")
_STOP = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "to",
    "of",
    "is",
    "are",
    "for",
    "in",
    "on",
    "it",
    "be",
    "we",
    "our",
    "with",
    "that",
    "this",
    "as",
    "at",
    "by",
}
splitter = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=120, separators=["\n## ", "\n\n", "\n", ". ", " "])


def active_embedder() -> str:
    return LOCAL_EMBEDDER if use_simulator("openai") else settings.openai_embedding_model


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > 4 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def hash_embed(text: str, dim: int | None = None) -> list[float]:
    dim = dim or settings.embedding_dim
    vec = [0.0] * dim
    tokens = [_stem(w) for w in _WORD.findall(text.lower()) if w not in _STOP]
    features = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:], strict=False)]
    for feature in features:
        digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if digest[4] & 1 else -1.0
        vec[index] += sign * (1.5 if "_" in feature else 1.0)
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


async def embed(texts: list[str]) -> tuple[str, list[list[float]]]:
    model = active_embedder()
    if model == LOCAL_EMBEDDER:
        return model, [hash_embed(t) for t in texts]
    import openai

    client = openai.AsyncOpenAI(api_key=settings.provider_key("openai"))
    try:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), 96):
            response = await client.embeddings.create(model=model, input=texts[start : start + 96], dimensions=settings.embedding_dim)
            vectors.extend(item.embedding for item in response.data)
    finally:
        await client.close()
    return model, vectors


def split(text: str) -> list[str]:
    return [chunk.strip() for chunk in splitter.split_text(text) if chunk.strip()]


async def ingest(
    session: AsyncSession, *, organization_id: int, title: str, content: str, source: str, mime_type: str, user_id: int | None
) -> Document:
    chunks = split(content)
    if not chunks:
        raise ValueError("Document has no extractable text")
    model, vectors = await embed(chunks)
    document = Document(
        organization_id=organization_id,
        title=title,
        source=source,
        mime_type=mime_type,
        content_hash=hashlib.sha256(content.encode()).hexdigest(),
        char_count=len(content),
        chunk_count=len(chunks),
        embedding_model=model,
        created_by=user_id,
    )
    session.add(document)
    await session.flush()
    session.add_all(
        DocumentChunk(
            organization_id=organization_id, document_id=document.id, ordinal=i, content=chunk, embedding_model=model, embedding=vector
        )
        for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
    )
    return document


@dataclass
class Passage:
    chunk_id: int
    document_id: int
    document: str
    content: str
    score: float

    def as_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "document": self.document,
            "content": self.content,
            "score": round(self.score, 4),
        }


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))  # both vectors are unit-normalised


async def search(session: AsyncSession, *, organization_id: int, query: str, top_k: int = 4) -> list[Passage]:
    if not query.strip():
        return []
    model, (vector,) = await embed([query])
    base = (
        select(DocumentChunk.id, DocumentChunk.document_id, Document.title, DocumentChunk.content, DocumentChunk.embedding)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(DocumentChunk.organization_id == organization_id, DocumentChunk.embedding_model == model)
    )
    if session.bind.dialect.name == "postgresql":
        from pgvector.sqlalchemy import Vector

        distance = DocumentChunk.embedding.op("<=>", return_type=Float())(
            bindparam("query_vec", vector, type_=Vector(settings.embedding_dim))
        )
        rows = (await session.execute(base.add_columns(distance.label("distance")).order_by("distance").limit(top_k))).all()
        return [Passage(r[0], r[1], r[2], r[3], 1 - float(r[5])) for r in rows]
    rows = (await session.execute(base)).all()
    ranked = sorted((Passage(r[0], r[1], r[2], r[3], _cosine(vector, r[4])) for r in rows), key=lambda p: p.score, reverse=True)
    return ranked[:top_k]
