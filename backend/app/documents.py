"""Uploaded documents: turn a PDF, DOCX, PPTX, Markdown or text file into plain text, and pick
the passages an agent needs. All local: parsing and passage ranking cost no API calls, and a
document's text reaches a model only as the few passages an agent asks for.

The plan named a small local embedding model for retrieval. BM25 (``engine.ranker``) is used
instead: it needs no model download and fits the free hosting plan's 512 MB of memory.
"""

from __future__ import annotations

import io
import re

from app.engine import ranker

MAX_BYTES = 4_000_000  # Vercel passes request bodies up to 4.5 MB
MAX_CHARS = 400_000  # ~100K tokens of text per document is plenty for passage search
KINDS = {"pdf": "pdf", "docx": "docx", "pptx": "pptx", "md": "md", "markdown": "md", "txt": "txt"}


class UnsupportedDocument(ValueError):
    pass


def kind_of(filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in KINDS:
        raise UnsupportedDocument("Upload a PDF, Word (.docx), PowerPoint (.pptx), Markdown or text file")
    return KINDS[ext]


def to_text(filename: str, data: bytes) -> tuple[str, str]:
    """(kind, text). Raises UnsupportedDocument for files we can't read."""
    if len(data) > MAX_BYTES:
        raise UnsupportedDocument("Files can be up to 4 MB")
    kind = kind_of(filename)
    try:
        if kind == "pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            text = "\n\n".join((page.extract_text() or "") for page in reader.pages[:300])
        elif kind == "docx":
            import docx

            d = docx.Document(io.BytesIO(data))
            parts = [p.text for p in d.paragraphs]
            for table in d.tables:
                for row in table.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
            text = "\n".join(parts)
        elif kind == "pptx":
            from pptx import Presentation

            prs = Presentation(io.BytesIO(data))
            slides = []
            for i, slide in enumerate(prs.slides, 1):
                bits = [sh.text_frame.text for sh in slide.shapes if getattr(sh, "has_text_frame", False)]
                slides.append(f"Slide {i}\n" + "\n".join(b for b in bits if b.strip()))
            text = "\n\n".join(slides)
        else:
            text = data.decode("utf-8", errors="replace")
    except UnsupportedDocument:
        raise
    except Exception as e:  # a corrupt or encrypted file
        raise UnsupportedDocument(f"Couldn't read {filename}: {str(e)[:120]}") from e
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 20:
        raise UnsupportedDocument(f"No readable text in {filename} (a scanned PDF needs OCR first)")
    return kind, text[:MAX_CHARS]


def doc_passages(docs: list[tuple[str, str]], question: str, k_per_doc: int = 3, budget_chars: int = 6_000) -> list[tuple[str, str]]:
    """[(filename, passage)] across documents that best answer the question, within a budget."""
    out: list[tuple[str, str]] = []
    used = 0
    per_doc = max(1_500, budget_chars // max(1, len(docs)))
    for name, text in docs:
        for p in ranker.top_passages(text, question, k=k_per_doc, budget_chars=per_doc):
            if used + len(p) > budget_chars:
                break
            out.append((name, p))
            used += len(p)
    return out
