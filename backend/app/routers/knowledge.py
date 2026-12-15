import io
from pathlib import PurePath

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import rag
from ..audit import record
from ..config import settings
from ..db import get_session
from ..models import Document, DocumentChunk, User
from ..schemas import DocumentText, SearchRequest
from ..security import current_user, require
from ..serializers import document_out

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])
TEXT_TYPES = {".txt": "text/plain", ".md": "text/markdown", ".csv": "text/csv", ".json": "application/json"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


@router.get("/documents")
async def list_documents(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    docs = (
        await session.scalars(select(Document).where(Document.organization_id == user.organization_id).order_by(Document.created_at.desc()))
    ).all()
    return {"items": [document_out(d) for d in docs], "embedder": rag.active_embedder()}


async def _ingest(session: AsyncSession, user: User, title: str, content: str, source: str, mime: str) -> dict:
    content = content.replace("\x00", "").strip()
    if len(content) > settings.max_document_chars:
        raise HTTPException(413, f"Document exceeds {settings.max_document_chars:,} characters")
    try:
        doc = await rag.ingest(
            session, organization_id=user.organization_id, title=title, content=content, source=source, mime_type=mime, user_id=user.id
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    record(
        session,
        org_id=user.organization_id,
        action="knowledge.ingested",
        subject_type="document",
        subject_id=doc.id,
        summary=f"'{title}' ingested ({doc.chunk_count} chunks, {doc.embedding_model})",
        actor=user,
    )
    await session.commit()
    return document_out(doc)


@router.post("/documents", status_code=201)
async def add_text(body: DocumentText, user: User = Depends(require("knowledge:write")), session: AsyncSession = Depends(get_session)):
    return await _ingest(session, user, body.title.strip(), body.content, "paste", "text/plain")


@router.post("/upload", status_code=201)
async def upload(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    user: User = Depends(require("knowledge:write")),
    session: AsyncSession = Depends(get_session),
):
    suffix = PurePath(file.filename or "").suffix.lower()
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File exceeds 10 MB")
    if suffix == ".pdf":
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            text = "\n\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(raw)).pages)
        except (PdfReadError, ValueError) as exc:
            raise HTTPException(422, f"Could not read PDF: {exc}")
        mime = "application/pdf"
    elif suffix in TEXT_TYPES:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(422, "Text files must be UTF-8 encoded")
        mime = TEXT_TYPES[suffix]
    else:
        raise HTTPException(415, "Supported formats: .pdf, .txt, .md, .csv, .json")
    name = (title or PurePath(file.filename or "document").stem).strip()[:200] or "Untitled"
    return await _ingest(session, user, name, text, "upload", mime)


@router.get("/documents/{document_id}/chunks")
async def chunks(document_id: int, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    doc = await session.scalar(select(Document).where(Document.id == document_id, Document.organization_id == user.organization_id))
    if not doc:
        raise HTTPException(404, "Document not found")
    rows = (await session.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc.id).order_by(DocumentChunk.ordinal))).all()
    return {"document": document_out(doc), "chunks": [{"ordinal": c.ordinal, "content": c.content} for c in rows]}


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: int, user: User = Depends(require("knowledge:write")), session: AsyncSession = Depends(get_session)):
    doc = await session.scalar(select(Document).where(Document.id == document_id, Document.organization_id == user.organization_id))
    if not doc:
        raise HTTPException(404, "Document not found")
    await session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
    record(
        session,
        org_id=user.organization_id,
        action="knowledge.deleted",
        subject_type="document",
        subject_id=doc.id,
        summary=f"'{doc.title}' removed from the knowledge base",
        actor=user,
    )
    await session.delete(doc)
    await session.commit()


@router.post("/search")
async def search(body: SearchRequest, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    passages = await rag.search(session, organization_id=user.organization_id, query=body.query, top_k=body.top_k)
    return {"query": body.query, "embedder": rag.active_embedder(), "results": [p.as_dict() for p in passages]}
