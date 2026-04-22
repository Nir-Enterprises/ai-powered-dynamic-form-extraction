"""Render PDF first page (or image passthrough) to PNG bytes for vision models."""

from io import BytesIO

import fitz  # PyMuPDF
from PIL import Image


def file_to_png_bytes(file_bytes: bytes, mime_type: str, max_side: int = 1600) -> tuple[bytes, str]:
    """
    Returns (png_bytes, mime) suitable for multimodal APIs.
    For PDF, renders page 0. For images, converts to PNG if needed.
    """
    mt = (mime_type or "").split(";")[0].strip().lower()

    if mt == "application/pdf":
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        if doc.page_count < 1:
            doc.close()
            raise ValueError("PDF has no pages")
        page = doc.load_page(0)
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        doc.close()
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    elif mt in ("image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif"):
        img = Image.open(BytesIO(file_bytes)).convert("RGB")
    else:
        raise ValueError(f"Unsupported type for vision pipeline: {mime_type}")

    w, h = img.size
    scale = min(1.0, max_side / max(w, h))
    if scale < 1.0:
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)

    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), "image/png"


def pdf_text_heuristic(file_bytes: bytes) -> str:
    """Extract plain text from PDF for non-AI fallback hints."""
    doc = fitz.open(stream=file_bytes, filetype="pdf")
    parts: list[str] = []
    for i in range(min(doc.page_count, 3)):
        parts.append(doc.load_page(i).get_text("text") or "")
    doc.close()
    return "\n".join(parts).strip()
