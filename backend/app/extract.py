"""Field extraction: Gemini (multimodal), Ollama vision, or heuristic fallback."""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import httpx

from .pdf_utils import file_to_png_bytes, pdf_text_heuristic

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT = """Identify all fillable form fields and visible key-value pairs in this document.
Return ONLY valid JSON (no markdown) with this shape:
{"fields":[{"label":"string","type":"text|date|number|checkbox|signature|other","value":"string or null"}]}
Rules:
- "label" is the field name or label shown on the form.
- "type" best guess from context.
- "value" is pre-filled content if visible, else null.
- Include every distinct field you can see; omit decorative text."""


def _normalize_fields(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label", "")).strip()
        if not label:
            continue
        ftype = str(item.get("type", "text")).strip().lower() or "text"
        val = item.get("value")
        if val is not None and not isinstance(val, (str, int, float, bool)):
            val = str(val)
        out.append({"label": label, "type": ftype, "value": val})
    return out


def _parse_json_from_model_text(text: str) -> list[dict[str, Any]]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    data = json.loads(text)
    if isinstance(data, dict) and "fields" in data:
        return _normalize_fields(list(data["fields"]))
    if isinstance(data, list):
        return _normalize_fields(data)
    return []


async def _extract_gemini(png_bytes: bytes) -> list[dict[str, Any]]:
    import google.generativeai as genai

    key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("No GOOGLE_API_KEY/GEMINI_API_KEY")
    genai.configure(api_key=key)
    model_name = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
    model = genai.GenerativeModel(model_name)
    resp = await model.generate_content_async(
        [
            EXTRACTION_PROMPT,
            {"mime_type": "image/png", "data": png_bytes},
        ]
    )
    text = (resp.text or "").strip()
    if not text:
        return []
    return _parse_json_from_model_text(text)


async def _extract_ollama(png_bytes: bytes) -> list[dict[str, Any]]:
    base = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    model = os.environ.get("OLLAMA_VISION_MODEL", "")
    if not model:
        raise RuntimeError("OLLAMA_VISION_MODEL not set")
    import base64

    b64 = base64.standard_b64encode(png_bytes).decode("ascii")
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": EXTRACTION_PROMPT,
                "images": [b64],
            }
        ],
        "stream": False,
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        r = await client.post(f"{base}/api/chat", json=payload)
        r.raise_for_status()
        body = r.json()
    msg = (body.get("message") or {}).get("content") or ""
    return _parse_json_from_model_text(msg)


def _heuristic_from_text(text: str) -> list[dict[str, Any]]:
    """Best-effort key: value lines when no multimodal model is configured."""
    fields: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if ":" not in line or len(line) < 3:
            continue
        key, rest = line.split(":", 1)
        key = key.strip()
        rest = rest.strip()
        if not key or len(key) > 200:
            continue
        fields.append({"label": key, "type": "text", "value": rest or None})
    return fields[:80]


async def extract_fields(file_bytes: bytes, mime_type: str) -> tuple[list[dict[str, Any]], str]:
    """
    Returns (fields, source) where source is 'gemini' | 'ollama' | 'heuristic'.
    """
    png: bytes | None = None
    try:
        png, _ = file_to_png_bytes(file_bytes, mime_type)
    except ValueError:
        png = None

    if os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY"):
        if png:
            try:
                fields = await _extract_gemini(png)
                if fields:
                    return fields, "gemini"
            except Exception as e:
                logger.warning("Gemini extraction failed: %s", e)

    if os.environ.get("OLLAMA_VISION_MODEL") and png:
        try:
            fields = await _extract_ollama(png)
            if fields:
                return fields, "ollama"
        except Exception as e:
            logger.warning("Ollama extraction failed: %s", e)

    if (mime_type or "").lower().startswith("application/pdf"):
        text = pdf_text_heuristic(file_bytes)
        return _heuristic_from_text(text), "heuristic"

    return [], "heuristic"
