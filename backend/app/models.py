from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    doc_type_key: Mapped[str] = mapped_column(String(256), nullable=False, default="default")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    extractions: Mapped[list["Extraction"]] = relationship(
        "Extraction", back_populates="document", cascade="all, delete-orphan"
    )


class GlobalField(Base):
    """User-added or learned fields available for future uploads of the same doc type."""

    __tablename__ = "global_fields"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    label: Mapped[str] = mapped_column(String(512), nullable=False)
    field_type: Mapped[str] = mapped_column(String(64), nullable=False, default="text")
    doc_type_key: Mapped[str] = mapped_column(String(256), nullable=False, default="default")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Extraction(Base):
    __tablename__ = "extractions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)  # ai | heuristic | merged
    fields_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    document: Mapped["Document"] = relationship("Document", back_populates="extractions")
