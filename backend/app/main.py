from __future__ import annotations

import json
import os
import re
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import Base, engine, get_db
from .extract import extract_fields
from .models import Document, Extraction, GlobalField
from .schemas import (
    FieldItem,
    NormalizeFieldBody,
    NormalizeFieldResponse,
    SaveFieldsBody,
    UploadAnalyzeResponse,
)

app = FastAPI(title="Dynamic Form Extraction API", version="0.1.0")

# Regex: any localhost / 127.0.0.1 port (dev servers) when frontend uses VITE_API_BASE (cross-origin)
_cors_regex = os.environ.get(
    "CORS_ORIGIN_REGEX",
    r"http://(127\.0\.0\.1|localhost)(:\d+)?$",
)
_origins_env = os.environ.get("CORS_ORIGINS", "").strip()
if _origins_env:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in _origins_env.split(",") if o.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=_cors_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)


def _label_key(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip()).casefold()


def _merge_fields(
    ai_fields: list[dict[str, Any]],
    registry_fields: list[GlobalField],
    extraction_source: str,
) -> tuple[list[FieldItem], str]:
    by_key: dict[str, FieldItem] = {}
    for f in ai_fields:
        if extraction_source in ("gemini", "ollama"):
            src_tag = "ai"
        elif extraction_source == "heuristic":
            src_tag = "heuristic"
        else:
            src_tag = "merged"
        item = FieldItem(
            label=str(f.get("label", "")),
            type=str(f.get("type", "text")),
            value=f.get("value"),
            source=src_tag,
        )
        by_key[_label_key(item.label)] = item

    for gf in registry_fields:
        k = _label_key(gf.label)
        if k not in by_key:
            by_key[k] = FieldItem(
                label=gf.label,
                type=gf.field_type,
                value=None,
                source="registry",
            )
        else:
            existing = by_key[k]
            if existing.source == "ai":
                existing.source = "merged"

    merged_source = extraction_source if extraction_source != "heuristic" else "heuristic"
    return list(by_key.values()), merged_source


@app.post("/api/upload-analyze", response_model=UploadAnalyzeResponse)
async def upload_analyze(
    file: UploadFile = File(...),
    doc_type_key: str = Form("default"),
    db: Session = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(400, "Missing filename")
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Empty file")

    mime = file.content_type or "application/octet-stream"
    ai_list, src = await extract_fields(raw, mime)

    doc = Document(filename=file.filename, mime_type=mime, doc_type_key=doc_type_key or "default")
    db.add(doc)
    db.flush()

    reg = list(
        db.scalars(
            select(GlobalField).where(GlobalField.doc_type_key == doc.doc_type_key)
        ).all()
    )
    merged, merged_src = _merge_fields(ai_list, reg, src)

    db.add(
        Extraction(
            document_id=doc.id,
            source=src,
            fields_json=json.dumps(ai_list, ensure_ascii=False),
        )
    )
    db.add(
        Extraction(
            document_id=doc.id,
            source="merged",
            fields_json=json.dumps([m.model_dump() for m in merged], ensure_ascii=False),
        )
    )
    db.commit()
    db.refresh(doc)

    return UploadAnalyzeResponse(
        document_id=doc.id,
        doc_type_key=doc.doc_type_key,
        fields=merged,
        extraction_source=merged_src,
    )


@app.post("/api/documents/{document_id}/save-fields")
def save_fields(document_id: int, body: SaveFieldsBody, db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(404, "Document not found")

    dtk = body.doc_type_key or doc.doc_type_key
    existing = {
        _label_key(g.label): g
        for g in db.scalars(select(GlobalField).where(GlobalField.doc_type_key == dtk)).all()
    }

    for f in body.fields:
        if not f.label.strip():
            continue
        k = _label_key(f.label)
        if k not in existing:
            gf = GlobalField(label=f.label.strip(), field_type=f.type or "text", doc_type_key=dtk)
            db.add(gf)
            existing[k] = gf

    db.add(
        Extraction(
            document_id=doc.id,
            source="saved",
            fields_json=json.dumps([x.model_dump() for x in body.fields], ensure_ascii=False),
        )
    )
    db.commit()
    return {"ok": True, "registered_field_count": len(existing)}


@app.post("/api/normalize-field", response_model=NormalizeFieldResponse)
async def normalize_field(body: NormalizeFieldBody):
    """Ask the model whether a new label matches an existing registry label (optional)."""
    new_l = body.new_label.strip()
    if not new_l:
        return NormalizeFieldResponse(matches_existing=False, canonical_label=None, suggestion=None)

    key = _label_key(new_l)
    for ex in body.existing_labels:
        if _label_key(ex) == key:
            return NormalizeFieldResponse(
                matches_existing=True, canonical_label=ex, suggestion=None
            )

    api_key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return NormalizeFieldResponse(
            matches_existing=False,
            canonical_label=None,
            suggestion="Set GOOGLE_API_KEY for AI-assisted normalization.",
        )

    import google.generativeai as genai

    genai.configure(api_key=api_key)
    model_name = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
    model = genai.GenerativeModel(model_name)
    prompt = (
        f'User wants to add field label: "{new_l}". '
        f"Existing labels: {json.dumps(body.existing_labels)}. "
        'Reply with JSON only: {"matches":true/false,"canonical":string|null,"reason":string}'
    )
    resp = await model.generate_content_async(prompt)
    text = (resp.text or "").strip()
    try:
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)
        data = json.loads(text)
        if data.get("matches") and data.get("canonical"):
            return NormalizeFieldResponse(
                matches_existing=True,
                canonical_label=str(data["canonical"]),
                suggestion=str(data.get("reason") or ""),
            )
        return NormalizeFieldResponse(
            matches_existing=False,
            canonical_label=None,
            suggestion=str(data.get("reason") or ""),
        )
    except (json.JSONDecodeError, TypeError):
        return NormalizeFieldResponse(
            matches_existing=False,
            canonical_label=None,
            suggestion="Could not parse model response.",
        )


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "gemini_configured": bool(os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")),
        "ollama_model": os.environ.get("OLLAMA_VISION_MODEL") or None,
    }
