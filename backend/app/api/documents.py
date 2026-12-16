"""Upload, list and delete the PM's own documents (private to the workspace)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.documents import MAX_BYTES, UnsupportedDocument, to_text
from app.models import Document
from app.security import Principal, current_principal

router = APIRouter(prefix="/api/documents", tags=["documents"])
MAX_DOCS = 20


def _out(d: Document) -> dict:
    return {"id": d.id, "filename": d.filename, "kind": d.kind, "chars": d.chars,
            "created_at": d.created_at.isoformat() if d.created_at else None}


@router.post("", status_code=201)
async def upload(file: UploadFile = File(...), p: Principal = Depends(current_principal),
                 session: Session = Depends(get_session)) -> dict:
    count = session.scalar(select(func.count()).select_from(Document).where(Document.workspace_id == p.workspace_id))
    if count >= MAX_DOCS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"You can keep up to {MAX_DOCS} documents. Delete one first.")
    data = await file.read(MAX_BYTES + 1)
    name = (file.filename or "document.txt")[-300:]
    try:
        kind, text = to_text(name, data)
    except UnsupportedDocument as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    doc = Document(workspace_id=p.workspace_id, uploaded_by=p.user.id, filename=name, kind=kind, chars=len(text), text=text)
    session.add(doc)
    session.commit()
    return _out(doc)


@router.get("")
def list_documents(p: Principal = Depends(current_principal), session: Session = Depends(get_session)) -> list[dict]:
    rows = session.scalars(select(Document).where(Document.workspace_id == p.workspace_id)
                           .order_by(Document.created_at.desc())).all()
    return [_out(d) for d in rows]


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: str, p: Principal = Depends(current_principal), session: Session = Depends(get_session)) -> None:
    doc = session.scalar(select(Document).where(Document.id == doc_id, Document.workspace_id == p.workspace_id))
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    session.delete(doc)
    session.commit()
