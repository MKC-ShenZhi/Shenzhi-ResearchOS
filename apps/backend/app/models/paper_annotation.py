"""Per-user PDF highlights and anchored notes."""
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class PaperAnnotationRow(Base):
    __tablename__ = 'paper_annotations'

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(Text, nullable=False)
    paper_id: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    selected_text: Mapped[str] = mapped_column(Text, nullable=False)
    note_content: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str] = mapped_column(String(16), nullable=False, server_default='yellow')
    anchor: Mapped[dict] = mapped_column(JSONB, nullable=False)
    document_fingerprint: Mapped[str | None] = mapped_column(String(128))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text('now()'))

    __table_args__ = (
        CheckConstraint('page_number > 0', name='ck_paper_annotations_page_positive'),
        CheckConstraint("kind IN ('highlight', 'note')", name='ck_paper_annotations_kind'),
        CheckConstraint("color IN ('yellow', 'green', 'blue', 'pink', 'purple')", name='ck_paper_annotations_color'),
        CheckConstraint('length(btrim(selected_text)) > 0 AND length(selected_text) <= 20000', name='ck_paper_annotations_text'),
        CheckConstraint('note_content IS NULL OR length(note_content) <= 20000', name='ck_paper_annotations_note_length'),
        CheckConstraint('version > 0', name='ck_paper_annotations_version'),
        Index('idx_paper_annotations_user_paper_page_created', 'user_id', 'paper_id', 'page_number', created_at.desc(), id.desc()),
        Index('idx_paper_annotations_user_paper_updated', 'user_id', 'paper_id', updated_at.desc(), id.desc()),
    )
