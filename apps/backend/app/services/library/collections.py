"""Collection membership is the source of truth for both sources and read state."""
from __future__ import annotations

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert

from app.core.database import session_scope
from app.core.errors import BusinessError
from app.core.time import utc_now
from app.models.collections import CollectionFolderRow, CollectionItemRow, CollectionUserStateRow
from app.models.private_paper import PrivatePaperRow
from app.models.reading_history import ReadingHistoryRow
from app.models.recommendation import UserInterestProfileRow
from app.schemas.collections import (
    CollectionDocumentItem, CollectionDocumentListResponse, CollectionFolder,
    CollectionPaperItem, CollectionPaperListResponse, FolderListResponse,
)
from app.services.knowledge.service import KnowledgeService
from app.services.recommendation.behavior import BehaviorEventService

SYSTEM_FOLDERS = {'want_to_read': '想读', 'reading': '在读', 'read': '已读'}
DEFAULT_FOLDERS = tuple(SYSTEM_FOLDERS.values())
CUSTOM_FOLDER_CAPACITY = 100


class CollectionService:
    def __init__(self, knowledge: KnowledgeService | None = None):
        self.knowledge = knowledge or KnowledgeService()

    @staticmethod
    async def _lock_membership(session, user_id: str) -> None:
        # Every membership writer (including uploads and views) takes this same
        # account lock before reading state. Disjoint folder replacements cannot race.
        await session.execute(insert(CollectionUserStateRow).values(user_id=user_id)
                              .on_conflict_do_nothing(index_elements=['user_id']))
        await session.execute(select(CollectionUserStateRow).where(
            CollectionUserStateRow.user_id == user_id,
        ).with_for_update())

    async def _ensure_defaults(self, session, user_id: str) -> list[CollectionFolderRow]:
        await self._lock_membership(session, user_id)
        folders = list(await session.scalars(select(CollectionFolderRow).where(
            CollectionFolderRow.user_id == user_id,
        ).order_by(CollectionFolderRow.created_at, CollectionFolderRow.id)))
        keys = {folder.system_key for folder in folders}
        names = {folder.name for folder in folders}
        for key, label in SYSTEM_FOLDERS.items():
            if key in keys:
                continue
            name, suffix = label, 1
            while name in names:
                name = f'{label}（系统{suffix}）'
                suffix += 1
            row = CollectionFolderRow(user_id=user_id, name=name, is_default=True, system_key=key)
            session.add(row)
            folders.append(row)
            names.add(name)
        await session.flush()
        return folders

    async def ensure_default_folders(self, user_id: str) -> None:
        async with session_scope() as session:
            await self._ensure_defaults(session, user_id)

    async def folders(self, user_id: str) -> FolderListResponse:
        async with session_scope() as session:
            rows = await self._ensure_defaults(session, user_id)
            counts = dict((folder_id, count) for folder_id, count in await session.execute(
                select(CollectionItemRow.folder_id, func.count(CollectionItemRow.id))
                .where(CollectionItemRow.folder_id.in_([row.id for row in rows]))
                .group_by(CollectionItemRow.folder_id)
            ))
            return FolderListResponse(folders=[CollectionFolder(
                id=row.id, name=row.name, is_default=row.is_default, system_key=row.system_key,
                paper_count=counts.get(row.id, 0),
            ) for row in rows])

    async def create_folder(self, user_id: str, name: str) -> CollectionFolder:
        name = name.strip()
        if not name:
            raise BusinessError(40001, '文件夹名称不能为空', 422)
        async with session_scope() as session:
            folders = await self._ensure_defaults(session, user_id)
            if any(folder.name == name for folder in folders):
                raise BusinessError(40002, '名称已存在', 409)
            row = CollectionFolderRow(user_id=user_id, name=name, is_default=False)
            session.add(row)
            await session.flush()
            return CollectionFolder(id=row.id, name=row.name, is_default=False, paper_count=0)

    async def rename_folder(self, user_id: str, folder_id: int, name: str) -> CollectionFolder:
        name = name.strip()
        if not name:
            raise BusinessError(40001, '文件夹名称不能为空', 422)
        async with session_scope() as session:
            folders = await self._ensure_defaults(session, user_id)
            row = await self._folder(session, user_id, folder_id)
            if row.system_key is not None:
                raise BusinessError(40006, '默认收藏夹不能重命名', 403)
            if any(folder.name == name and folder.id != folder_id for folder in folders):
                raise BusinessError(40002, '名称已存在', 409)
            row.name = name
            row.updated_at = utc_now()
            count = await session.scalar(select(func.count(CollectionItemRow.id)).where(
                CollectionItemRow.folder_id == folder_id))
            return CollectionFolder(id=row.id, name=row.name, is_default=row.is_default,
                                    system_key=row.system_key, paper_count=count or 0)

    async def delete_folder(self, user_id: str, folder_id: int) -> None:
        async with session_scope() as session:
            folders = await self._ensure_defaults(session, user_id)
            row = await self._folder(session, user_id, folder_id)
            if row.system_key is not None:
                raise BusinessError(40006, '默认收藏夹不能删除', 403)
            sources = list(await session.execute(select(
                CollectionItemRow.source_type, CollectionItemRow.source_id,
            ).where(CollectionItemRow.folder_id == folder_id)))
            for source_type, source_id in sources:
                existing = await self._membership(session, user_id, source_type, source_id)
                desired = [folder.id for folder in folders if folder.system_key is None
                           and folder.id in existing and folder.id != folder_id]
                # _replace validates private PDFs cannot lose their last custom
                # folder. A failure rolls back the entire folder deletion.
                await self._replace(session, user_id, source_type, source_id, desired, folders)
            await session.delete(row)

    async def _membership(self, session, user_id: str, source_type: str, source_id: str) -> set[int]:
        return set(await session.scalars(select(CollectionItemRow.folder_id).join(
            CollectionFolderRow, CollectionFolderRow.id == CollectionItemRow.folder_id,
        ).where(CollectionFolderRow.user_id == user_id,
                CollectionItemRow.source_type == source_type, CollectionItemRow.source_id == source_id)))

    @staticmethod
    async def _validate_source(session, user_id: str, source_type: str, source_id: str) -> None:
        if source_type not in ('platform', 'private_upload') or not source_id.strip():
            raise BusinessError(40001, '文献来源或 ID 无效', 422)
        if source_type == 'private_upload':
            # Canonical decimal IDs prevent aliasing e.g. 01 and 1.
            if (not source_id.isascii() or not source_id.isdecimal() or len(source_id) > 10
                    or str(int(source_id)) != source_id or not 1 <= int(source_id) <= 2_147_483_647):
                raise BusinessError(40001, '私有论文 ID 无效', 422)
            owned = await session.scalar(select(PrivatePaperRow.id).where(
                PrivatePaperRow.user_id == user_id, PrivatePaperRow.id == int(source_id)))
            if owned is None:
                raise BusinessError(40401, '私有论文不存在', 404)

    async def _replace(self, session, user_id: str, source_type: str, source_id: str,
                       folder_ids: list[int], folders: list[CollectionFolderRow]) -> None:
        await self._validate_source(session, user_id, source_type, source_id)
        by_id = {folder.id: folder for folder in folders}
        requested = set(folder_ids)
        if requested - by_id.keys():
            raise BusinessError(40003, '包含不存在的文件夹', 400)
        custom = {folder_id for folder_id in requested if by_id[folder_id].system_key is None}
        requested_states = {by_id[folder_id].system_key for folder_id in requested if by_id[folder_id].system_key}
        if len(requested_states) > 1:
            raise BusinessError(40007, '每篇收藏文献只能有一个阅读状态', 400)
        if requested_states and not custom:
            raise BusinessError(40007, '请先选择自定义文件夹，再设置阅读状态', 400)
        if source_type == 'private_upload' and not custom:
            raise BusinessError(40008, '个人 PDF 必须保留至少一个自定义文件夹，请先移动或删除文件', 409)
        existing = await self._membership(session, user_id, source_type, source_id)
        old_custom = {folder_id for folder_id in existing if by_id[folder_id].system_key is None}
        old_status = next((by_id[folder_id].system_key for folder_id in existing if by_id[folder_id].system_key), None)
        status = (next(iter(requested_states), None) or old_status) if custom else None
        if custom and status is None:
            # A paper may have been opened before its first collection (or
            # before a later re-collection). History is scoped to this user;
            # it supplies only the initial state, never overwrites a manual one.
            viewed_at = await session.scalar(select(ReadingHistoryRow.last_viewed_at).where(
                ReadingHistoryRow.user_id == user_id, ReadingHistoryRow.paper_id == source_id,
            )) if source_type == 'platform' else None
            status = 'reading' if viewed_at is not None else 'want_to_read'
        desired = custom | {folder.id for folder in folders if status and folder.system_key == status}
        for folder_id in desired - existing:
            if by_id[folder_id].system_key is None:
                count = await session.scalar(select(func.count(CollectionItemRow.id)).where(
                    CollectionItemRow.folder_id == folder_id))
                if (count or 0) >= CUSTOM_FOLDER_CAPACITY:
                    raise BusinessError(40005, '每个自定义文件夹最多收藏 100 篇文献', 400)
        if existing - desired:
            await session.execute(delete(CollectionItemRow).where(
                CollectionItemRow.source_type == source_type, CollectionItemRow.source_id == source_id,
                CollectionItemRow.folder_id.in_(existing - desired)))
        for folder_id in desired - existing:
            session.add(CollectionItemRow(folder_id=folder_id, source_type=source_type, source_id=source_id))
        await session.flush()
        if source_type == 'platform':
            if bool(old_custom) != bool(custom):
                await BehaviorEventService().record_explicit(
                    session, user_id=user_id, event_type='paper_collect' if custom else 'paper_uncollect',
                    entity_type='paper', entity_id=source_id)
            if status == 'read' and old_status != 'read':
                await BehaviorEventService().record_explicit(
                    session, user_id=user_id, event_type='paper_read', entity_type='paper', entity_id=source_id)
            if old_status != status:
                # Manual regression from read must also invalidate the cached
                # profile, without inventing a second completion event.
                await session.execute(delete(UserInterestProfileRow).where(UserInterestProfileRow.user_id == user_id))

    async def update_document_folders(self, user_id: str, source_type: str, source_id: str, folder_ids: list[int]) -> None:
        async with session_scope() as session:
            folders = await self._ensure_defaults(session, user_id)
            await self._replace(session, user_id, source_type, source_id, folder_ids, folders)

    async def update_paper_folders(self, user_id: str, paper_id: str, folder_ids: list[int]) -> None:
        await self.update_document_folders(user_id, 'platform', paper_id, folder_ids)

    async def set_reading_status(self, user_id: str, source_type: str, source_id: str, status: str) -> None:
        async with session_scope() as session:
            folders = await self._ensure_defaults(session, user_id)
            await self._set_reading_status(session, user_id, source_type, source_id, status, folders)

    async def _set_reading_status(self, session, user_id, source_type, source_id, status, folders) -> None:
        if status not in SYSTEM_FOLDERS:
            raise BusinessError(40001, '阅读状态无效', 422)
        await self._validate_source(session, user_id, source_type, source_id)
        existing = await self._membership(session, user_id, source_type, source_id)
        custom = [folder.id for folder in folders if folder.system_key is None and folder.id in existing]
        if not custom:
            raise BusinessError(40007, '收藏到自定义文件夹后才能设置阅读状态', 409)
        state_folder = next(folder.id for folder in folders if folder.system_key == status)
        await self._replace(session, user_id, source_type, source_id, [*custom, state_folder], folders)

    async def advance_reading(self, session, user_id: str, source_type: str, source_id: str) -> str | None:
        folders = await self._ensure_defaults(session, user_id)
        existing = await self._membership(session, user_id, source_type, source_id)
        status = next((folder.system_key for folder in folders if folder.id in existing and folder.system_key), None)
        if status == 'want_to_read':
            await self._set_reading_status(session, user_id, source_type, source_id, 'reading', folders)
            return 'reading'
        return status

    async def remove_paper(self, user_id: str, folder_id: int, paper_id: str, source_type: str = 'platform') -> None:
        async with session_scope() as session:
            folders = await self._ensure_defaults(session, user_id)
            row = await self._folder(session, user_id, folder_id)
            existing = await self._membership(session, user_id, source_type, paper_id)
            if folder_id not in existing:
                raise BusinessError(40401, '文献不在该文件夹中', 404)
            if row.system_key:
                raise BusinessError(40007, '不能单独移除阅读状态，请修改状态或取消收藏', 409)
            custom = [folder.id for folder in folders if folder.system_key is None and folder.id in existing and folder.id != folder_id]
            await self._replace(session, user_id, source_type, paper_id, custom, folders)

    async def move_paper(self, user_id: str, folder_id: int, paper_id: str, target_folder_id: int,
                         source_type: str = 'platform') -> None:
        if folder_id == target_folder_id:
            raise BusinessError(40004, '目标文件夹不能与当前文件夹相同', 400)
        async with session_scope() as session:
            folders = await self._ensure_defaults(session, user_id)
            source = await self._folder(session, user_id, folder_id)
            target = await self._folder(session, user_id, target_folder_id)
            existing = await self._membership(session, user_id, source_type, paper_id)
            if folder_id not in existing:
                raise BusinessError(40401, '文献不在该文件夹中', 404)
            custom = {folder.id for folder in folders if folder.system_key is None and folder.id in existing}
            if target.system_key:
                desired = [*custom, target.id]
            else:
                if source.system_key is None:
                    custom.discard(source.id)
                desired = [*custom, target.id]
            await self._replace(session, user_id, source_type, paper_id, desired, folders)

    async def paper_folders(self, user_id: str, paper_id: str) -> list[int]:
        await self.ensure_default_folders(user_id)
        return (await self.paper_folder_map(user_id, [paper_id])).get(paper_id, [])

    async def papers(self, user_id: str, folder_id: int, page: int, page_size: int) -> CollectionPaperListResponse:
        # Legacy split UI receives platform records here; private PDFs still use
        # /private-papers?folder_id=. The unified listing below includes both.
        async with session_scope() as session:
            await self._folder(session, user_id, folder_id)
            query = select(CollectionItemRow).where(CollectionItemRow.folder_id == folder_id,
                                                    CollectionItemRow.source_type == 'platform')
            rows = list(await session.scalars(query.order_by(CollectionItemRow.created_at.desc(), CollectionItemRow.id.desc())
                                              .offset((page - 1) * page_size).limit(page_size)))
            total = await session.scalar(select(func.count()).select_from(query.subquery()))
        return await self._platform_response([(row.source_id, row.created_at) for row in rows], total or 0, page, page_size)

    async def collected_papers(self, user_id: str, page: int, page_size: int) -> CollectionPaperListResponse:
        async with session_scope() as session:
            grouped = select(CollectionItemRow.source_id.label('paper_id'),
                             func.min(CollectionItemRow.created_at).label('added_at')).join(
                CollectionFolderRow, CollectionFolderRow.id == CollectionItemRow.folder_id,
            ).where(CollectionFolderRow.user_id == user_id, CollectionFolderRow.system_key.is_(None),
                    CollectionItemRow.source_type == 'platform').group_by(CollectionItemRow.source_id).subquery()
            rows = list(await session.execute(select(grouped).order_by(grouped.c.added_at.desc(), grouped.c.paper_id)
                                              .offset((page - 1) * page_size).limit(page_size)))
            total = await session.scalar(select(func.count()).select_from(grouped))
        return await self._platform_response(rows, total or 0, page, page_size)

    async def _platform_response(self, rows, total, page, page_size) -> CollectionPaperListResponse:
        summaries = await self.knowledge.batch_get_papers([paper_id for paper_id, _ in rows])
        by_id = {paper.id: paper for paper in summaries}
        return CollectionPaperListResponse(items=[CollectionPaperItem.model_validate({
            **self._paper_data(by_id.get(paper_id), paper_id), 'paper_id': paper_id, 'added_at': added_at,
        }) for paper_id, added_at in rows], total=total, page=page, page_size=page_size)

    async def documents(self, user_id: str, page: int, page_size: int, folder_id: int | None = None) -> CollectionDocumentListResponse:
        async with session_scope() as session:
            folders = await self._ensure_defaults(session, user_id)
            if folder_id is not None:
                await self._folder(session, user_id, folder_id)
            grouped = select(CollectionItemRow.source_type, CollectionItemRow.source_id,
                             func.min(CollectionItemRow.created_at).label('added_at')).join(
                CollectionFolderRow, CollectionFolderRow.id == CollectionItemRow.folder_id,
            ).where(CollectionFolderRow.user_id == user_id)
            grouped = grouped.where(CollectionItemRow.folder_id == folder_id) if folder_id is not None else grouped.where(CollectionFolderRow.system_key.is_(None))
            grouped = grouped.group_by(CollectionItemRow.source_type, CollectionItemRow.source_id).subquery()
            rows = list(await session.execute(select(grouped).order_by(grouped.c.added_at.desc(), grouped.c.source_type, grouped.c.source_id)
                                              .offset((page - 1) * page_size).limit(page_size)))
            total = await session.scalar(select(func.count()).select_from(grouped))
            private_ids = [int(row.source_id) for row in rows if row.source_type == 'private_upload']
            # Never load PDF binary content for a list response.
            private = {str(row.id): row for row in await session.execute(select(
                PrivatePaperRow.id, PrivatePaperRow.title, PrivatePaperRow.filename, PrivatePaperRow.size_bytes,
            ).where(PrivatePaperRow.user_id == user_id, PrivatePaperRow.id.in_(private_ids)))} if private_ids else {}
            memberships = {(row.source_type, row.source_id): set() for row in rows}
            if rows:
                for source_type, source_id, member_folder_id in await session.execute(select(
                    CollectionItemRow.source_type, CollectionItemRow.source_id, CollectionItemRow.folder_id,
                ).join(CollectionFolderRow, CollectionFolderRow.id == CollectionItemRow.folder_id).where(
                    CollectionFolderRow.user_id == user_id,
                    tuple_(CollectionItemRow.source_type, CollectionItemRow.source_id).in_(list(memberships)),
                )):
                    memberships[(source_type, source_id)].add(member_folder_id)
        platforms = [row.source_id for row in rows if row.source_type == 'platform']
        summaries = {paper.id: paper for paper in await self.knowledge.batch_get_papers(platforms)}
        items = []
        for row in rows:
            ids = memberships[(row.source_type, row.source_id)]
            status = next(folder.system_key for folder in folders if folder.id in ids and folder.system_key)
            if row.source_type == 'platform':
                summary = self._paper_data(summaries.get(row.source_id), row.source_id)
                metadata = {key: summary[key] for key in ('title', 'authors', 'year', 'venue', 'is_available') if key in summary}
            else:
                pdf = private.get(row.source_id)
                if pdf is None:
                    raise BusinessError(20004, '私有论文收藏关联损坏', 500)
                metadata = {'title': pdf.title, 'filename': pdf.filename, 'size_bytes': pdf.size_bytes}
            items.append(CollectionDocumentItem(source_type=row.source_type, source_id=row.source_id,
                added_at=row.added_at, reading_status=status,
                folder_ids=sorted(folder.id for folder in folders if folder.system_key is None and folder.id in ids), **metadata))
        return CollectionDocumentListResponse(items=items, total=total or 0, page=page, page_size=page_size)

    async def collector_counts(self, paper_ids: list[str]) -> dict[str, int]:
        if not paper_ids:
            return {}
        async with session_scope() as session:
            rows = await session.execute(select(CollectionItemRow.source_id,
                func.count(func.distinct(CollectionFolderRow.user_id))).join(
                CollectionFolderRow, CollectionFolderRow.id == CollectionItemRow.folder_id,
            ).where(CollectionItemRow.source_type == 'platform', CollectionFolderRow.system_key.is_(None),
                    CollectionItemRow.source_id.in_(list(dict.fromkeys(paper_ids)))).group_by(CollectionItemRow.source_id))
            return {paper_id: int(total) for paper_id, total in rows}

    async def paper_folder_map(self, user_id: str, paper_ids: list[str]) -> dict[str, list[int]]:
        if not paper_ids:
            return {}
        async with session_scope() as session:
            rows = await session.execute(select(CollectionItemRow.source_id, CollectionItemRow.folder_id).join(
                CollectionFolderRow, CollectionFolderRow.id == CollectionItemRow.folder_id,
            ).where(CollectionFolderRow.user_id == user_id, CollectionItemRow.source_type == 'platform',
                    CollectionFolderRow.system_key.is_(None),
                    CollectionItemRow.source_id.in_(list(dict.fromkeys(paper_ids)))))
            membership: dict[str, list[int]] = {}
            for paper_id, folder_id in rows:
                membership.setdefault(paper_id, []).append(folder_id)
        return {paper_id: sorted(ids) for paper_id, ids in membership.items()}

    @staticmethod
    def _paper_data(summary, paper_id: str) -> dict:
        if summary is not None:
            return {**summary.model_dump(), 'is_available': True}
        return {'id': paper_id, 'title': '论文暂不可用', 'provenance': {'external_id': paper_id}, 'is_available': False}

    @staticmethod
    async def _folder(session, user_id: str, folder_id: int) -> CollectionFolderRow:
        row = await session.scalar(select(CollectionFolderRow).where(
            CollectionFolderRow.id == folder_id, CollectionFolderRow.user_id == user_id))
        if row is None:
            raise BusinessError(40402, '文件夹不存在', 404)
        return row
