from typing import Any

from pydantic import BaseModel, Field


class FieldItem(BaseModel):
    label: str
    type: str = "text"
    value: str | int | float | bool | None = None
    source: str | None = None  # ai | registry | merged


class UploadAnalyzeResponse(BaseModel):
    document_id: int
    doc_type_key: str
    fields: list[FieldItem]
    extraction_source: str


class SaveFieldsBody(BaseModel):
    doc_type_key: str = "default"
    fields: list[FieldItem] = Field(default_factory=list)


class NormalizeFieldBody(BaseModel):
    new_label: str
    existing_labels: list[str] = Field(default_factory=list)


class NormalizeFieldResponse(BaseModel):
    matches_existing: bool
    canonical_label: str | None = None
    suggestion: str | None = None
