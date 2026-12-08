"""User and paper scoped persistence operations for PDF annotations."""
from __future__ import annotations

from sqlalchemy import func, or_, select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import session_scope
from app.core.errors import BusinessError
from app.models.paper_annotation import PaperAnnotationRow
from app.schemas.paper_annotation import (
    AnnotationCreateRequest,
    AnnotationItem,
    AnnotationListResponse,
    AnnotationOverlayResponse,
    AnnotationUpdateRequest,
)


class PaperAnnotationService:
    async def create(self, user_id: str, paper_id: str, payload: AnnotationCreateRequest) -> AnnotationItem:
        async with session_scope() as session:
            row = PaperAnnotationRow(
                user_id=user_id, paper_id=paper_id,
                **payload.model_dump(mode='json'),
            )
            session.add(row)
            await session.flush()
            await session.refresh(row)
            return AnnotationItem.model_validate(row)

    async def list(
        self, user_id: str, paper_id: str, *, page: int, page_size: int,
        query: str = '', kind: str = 'all',
    ) -> AnnotationListResponse:
        conditions = self._scope(user_id, paper_id)
        if kind == 'note':
            conditions.append(PaperAnnotationRow.kind == 'note')
        elif kind == 'highlight':
            conditions.append(PaperAnnotationRow.kind == 'highlight')
        search = query.strip()
        if search:
            literal = search.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            pattern = f'%{literal}%'
            conditions.append(or_(
                PaperAnnotationRow.selected_text.ilike(pattern, escape='\\'),
                PaperAnnotationRow.note_content.ilike(pattern, escape='\\'),
            ))
        async with session_scope() as session:
            total = int(await session.scalar(select(func.count()).select_from(PaperAnnotationRow).where(*conditions)) or 0)
            rows = await session.scalars(
                select(PaperAnnotationRow).where(*conditions)
                .order_by(PaperAnnotationRow.created_at.desc(), PaperAnnotationRow.id.desc())
                .offset((page - 1) * page_size).limit(page_size)
            )
            return AnnotationListResponse(
                items=[AnnotationItem.model_validate(row) for row in rows],
                total=total, page=page, page_size=page_size,
            )

    async def overlay(self, user_id: str, paper_id: str, page_number: int) -> AnnotationOverlayResponse:
        async with session_scope() as session:
            rows = await session.scalars(
                select(PaperAnnotationRow).where(
                    *self._scope(user_id, paper_id),
                    PaperAnnotationRow.page_number == page_number,
                ).order_by(PaperAnnotationRow.created_at, PaperAnnotationRow.id)
            )
            return AnnotationOverlayResponse(
                items=[AnnotationItem.model_validate(row) for row in rows], page_number=page_number,
            )

    async def update(
        self, user_id: str, paper_id: str, annotation_id: int,
        payload: AnnotationUpdateRequest,
    ) -> AnnotationItem:
        values = payload.model_dump(exclude={'expected_version'}, exclude_unset=True)
        values['version'] = PaperAnnotationRow.version + 1
        values['updated_at'] = func.now()
        async with session_scope() as session:
            row = await session.scalar(
                update(PaperAnnotationRow)
                .where(
                    *self._scope(user_id, paper_id),
                    PaperAnnotationRow.id == annotation_id,
                    PaperAnnotationRow.version == payload.expected_version,
                )
                .values(**values).returning(PaperAnnotationRow)
            )
            if row is not None:
                return AnnotationItem.model_validate(row)
            await self._raise_missing_or_conflict(session, user_id, paper_id, annotation_id, payload.expected_version)
        raise AssertionError('unreachable')

    async def delete(self, user_id: str, paper_id: str, annotation_id: int, expected_version: int) -> None:
        async with session_scope() as session:
            deleted = await session.scalar(
                delete(PaperAnnotationRow).where(
                    *self._scope(user_id, paper_id),
                    PaperAnnotationRow.id == annotation_id,
                    PaperAnnotationRow.version == expected_version,
                ).returning(PaperAnnotationRow.id)
            )
            if deleted is not None:
                return
            await self._raise_missing_or_conflict(session, user_id, paper_id, annotation_id, expected_version)

    @staticmethod
    def _scope(user_id: str, paper_id: str) -> list:
        return [PaperAnnotationRow.user_id == user_id, PaperAnnotationRow.paper_id == paper_id]

    async def _raise_missing_or_conflict(
        self, session: AsyncSession, user_id: str, paper_id: str, annotation_id: int, expected_version: int,
    ) -> None:
        current_version = await session.scalar(select(PaperAnnotationRow.version).where(
            *self._scope(user_id, paper_id), PaperAnnotationRow.id == annotation_id,
        ))
        if current_version is None:
            raise BusinessError(40402, '标注不存在', 404)
        raise BusinessError(20008, '标注已在其他位置更新，请重新加载', 409)
