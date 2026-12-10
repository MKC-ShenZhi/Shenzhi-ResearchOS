"""SQLAlchemy models for user paper collections."""
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CollectionUserStateRow(Base):
    __tablename__ = 'collection_user_states'

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    initialized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text('now()'))


class CollectionFolderRow(Base):
    __tablename__ = 'collection_folders'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    system_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    icon_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    color_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text('now()'))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text('now()'))

    __table_args__ = (
        UniqueConstraint('user_id', 'name', name='uq_collection_folders_user_name'),
        UniqueConstraint('user_id', 'system_key', name='uq_collection_folders_user_system_key'),
        CheckConstraint("(is_default AND system_key IS NOT NULL AND system_key IN ('want_to_read', 'reading', 'read')) OR (NOT is_default AND system_key IS NULL)", name='ck_collection_folders_system_key'),
        CheckConstraint('NOT is_default OR (icon_key IS NULL AND color_key IS NULL)', name='ck_collection_folders_system_appearance'),
        Index('idx_collection_folders_user_created', 'user_id', 'created_at', 'id'),
    )


class CollectionItemRow(Base):
    __tablename__ = 'collection_items'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    folder_id: Mapped[int] = mapped_column(
        Integer, ForeignKey('collection_folders.id', ondelete='CASCADE'), nullable=False,
    )
    source_type: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text('now()'))

    __table_args__ = (
        UniqueConstraint('folder_id', 'source_type', 'source_id', name='uq_collection_items_folder_source'),
        CheckConstraint("source_type IN ('platform', 'private_upload')", name='ck_collection_items_source_type'),
        CheckConstraint("length(trim(source_id)) > 0 AND (source_type != 'private_upload' OR source_id ~ '^[1-9][0-9]*$')", name='ck_collection_items_source_id'),
        Index('idx_collection_items_source', 'source_type', 'source_id'),
        Index('idx_collection_items_folder_created', 'folder_id', 'created_at'),
    )
