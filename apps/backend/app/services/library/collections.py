"""Collection membership is the source of truth for both sources and read state."""
from __future__ import annotations

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.database import session_scope
from app.core.errors import BusinessError
from app.core.time import utc_now
from app.models.collections import CollectionFolderRow, CollectionItemRow, CollectionUserStateRow
from app.models.private_paper import PrivatePaperRow
from app.models.discovery_pool import DiscoveryPoolPaperRow
from app.models.reading_history import ReadingHistoryRow
from app.models.recommendation import UserInterestProfileRow
from app.schemas.collections import (
    CollectionFolder, FolderAppearance,
    FolderListResponse,
)
from app.services.knowledge.service import KnowledgeService
from app.schemas.library import LibraryFolder, LibraryItem, LibraryListResponse, LibraryQuery
from app.services.home_feed.rules import displayable_image_id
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
                icon_key=row.icon_key, color_key=row.color_key,
                paper_count=counts.get(row.id, 0),
            ) for row in rows])

    async def create_folder(self, user_id: str, name: str, *, appearance: FolderAppearance | None = None) -> CollectionFolder:
        name = name.strip()
        if not name:
            raise BusinessError(40001, '文件夹名称不能为空', 422)
        async with session_scope() as session:
            folders = await self._ensure_defaults(session, user_id)
            if any(folder.name == name for folder in folders):
                raise BusinessError(40002, '名称已存在', 409)
            values = appearance.model_dump(include={'icon_key', 'color_key'}, exclude_unset=True) if appearance else {}
            row = CollectionFolderRow(user_id=user_id, name=name, is_default=False, **values)
            session.add(row)
            await session.flush()
            return CollectionFolder(id=row.id, name=row.name, is_default=False, paper_count=0,
                                    icon_key=row.icon_key, color_key=row.color_key)

    async def rename_folder(self, user_id: str, folder_id: int, name: str, *, appearance: FolderAppearance | None = None) -> CollectionFolder:
        name = name.strip()
        if not name:
            raise BusinessError(40001, '文件夹名称不能为空', 422)
        async with session_scope() as session:
            folders = await self._ensure_defaults(session, user_id)
            row = await self._folder(session, user_id, folder_id)
            if row.system_key is not None:
                raise BusinessError(40006, '默认收藏夹不能修改', 403)
            if any(folder.name == name and folder.id != folder_id for folder in folders):
                raise BusinessError(40002, '名称已存在', 409)
            row.name = name
            if appearance:
                for field, value in appearance.model_dump(include={'icon_key', 'color_key'}, exclude_unset=True).items():
                    setattr(row, field, value)
            row.updated_at = utc_now()
            count = await session.scalar(select(func.count(CollectionItemRow.id)).where(
                CollectionItemRow.folder_id == folder_id))
            return CollectionFolder(id=row.id, name=row.name, is_default=row.is_default,
                                    system_key=row.system_key, paper_count=count or 0,
                                    icon_key=row.icon_key, color_key=row.color_key)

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
        first_added_at = await session.scalar(select(func.min(CollectionItemRow.created_at)).where(
            CollectionItemRow.source_type == source_type, CollectionItemRow.source_id == source_id,
            CollectionItemRow.folder_id.in_(old_custom),
        )) if old_custom else None
        first_added_at = first_added_at or utc_now()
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
            values = {'created_at': first_added_at} if folder_id in custom else {}
            session.add(CollectionItemRow(folder_id=folder_id, source_type=source_type, source_id=source_id, **values))
        if custom & existing:
            # Normalize older memberships as well: removing the formerly oldest
            # custom folder must not make a document appear newly added.
            await session.execute(update(CollectionItemRow).where(
                CollectionItemRow.source_type == source_type, CollectionItemRow.source_id == source_id,
                CollectionItemRow.folder_id.in_(custom & existing),
            ).values(created_at=first_added_at))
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

    async def documents(self, user_id: str, params: LibraryQuery) -> LibraryListResponse:
        """Deduplicate before filtering; metadata search/sort precedes pagination."""
        async with session_scope() as session:
            folders = await self._ensure_defaults(session, user_id)
            by_id = {folder.id: folder for folder in folders}
            if params.folder_id is not None:
                await self._folder(session, user_id, params.folder_id)
            memberships = list(await session.execute(select(
                CollectionItemRow.source_type, CollectionItemRow.source_id,
                CollectionItemRow.folder_id, CollectionItemRow.created_at,
            ).where(CollectionItemRow.folder_id.in_(by_id))))
            grouped: dict[tuple[str, str], dict] = {}
            for source_type, source_id, folder_id, created_at in memberships:
                document = grouped.setdefault((source_type, source_id), {
                    'source_type': source_type, 'source_id': source_id,
                    'folders': [], 'custom_times': [], 'states': [],
                })
                folder = by_id[folder_id]
                document['folders'].append(LibraryFolder(id=folder.id, name=folder.name, system_key=folder.system_key,
                                                        icon_key=folder.icon_key, color_key=folder.color_key))
                if folder.system_key is None:
                    document['custom_times'].append(created_at)
                else:
                    document['states'].append(folder.system_key)

            candidates = []
            for document in grouped.values():
                if not document['custom_times'] or len(document['states']) != 1:
                    raise BusinessError(20004, '文献收藏状态不完整，请稍后重试', 500)
                document['added_at'] = min(document.pop('custom_times'))
                document['reading_status'] = document.pop('states')[0]
                if params.source_type and document['source_type'] != params.source_type:
                    continue
                if params.reading_status and document['reading_status'] != params.reading_status:
                    continue
                if params.folder_id is not None and not any(folder.id == params.folder_id for folder in document['folders']):
                    continue
                document['folders'].sort(key=lambda folder: (folder.system_key is None, folder.id))
                candidates.append(document)

            # For the default date sort, all filtering is already determined by
            # database facts. Enrich only this page. Title/year sort and keyword
            # search need metadata for the entire filtered candidate set.
            metadata_query = bool(params.query.strip()) or params.sort_by != 'added_at'
            total = len(candidates)
            if not metadata_query:
                candidates = self._sort_documents(candidates, params)
                start = (params.page - 1) * params.page_size
                candidates = candidates[start:start + params.page_size]
            private_ids = [int(item['source_id']) for item in candidates if item['source_type'] == 'private_upload']
            private = {str(row.id): row for row in await session.execute(select(
                PrivatePaperRow.id, PrivatePaperRow.title, PrivatePaperRow.filename,
            ).where(PrivatePaperRow.user_id == user_id, PrivatePaperRow.id.in_(private_ids)))} if private_ids else {}
            platform_ids = [item['source_id'] for item in candidates if item['source_type'] == 'platform']
            images = {paper_id: image_id for paper_id, image_id in await session.execute(select(
                DiscoveryPoolPaperRow.paper_id, DiscoveryPoolPaperRow.image_id,
            ).where(DiscoveryPoolPaperRow.paper_id.in_(platform_ids)))} if platform_ids else {}

        summaries = {}
        # Reuse the existing Knowledge detail cache, with bounded batches. Never
        # send private identifiers or file content to the Knowledge service.
        for offset in range(0, len(platform_ids), 40):
            summaries.update({paper.id: paper for paper in await self.knowledge.batch_get_papers(platform_ids[offset:offset + 40])})
        items = []
        terms = params.query.strip().casefold().split()
        for document in candidates:
            source_id = document['source_id']
            filename = ''
            if document['source_type'] == 'platform':
                metadata = self._paper_data(summaries.get(source_id), source_id)
                fields = {key: metadata[key] for key in ('title', 'authors', 'year', 'venue', 'is_available') if key in metadata}
                image_id = images.get(source_id)
                fields['thumbnail_url'] = f'/api/paper-images/{image_id[len("/images/"):]}' if displayable_image_id(image_id) else None
            else:
                pdf = private.get(source_id)
                fields = {'title': pdf.title if pdf else '文件暂不可用', 'is_available': pdf is not None}
                filename = pdf.filename if pdf else ''
            item = LibraryItem(**document, **fields)
            searchable = ' '.join([item.title, *item.authors, item.venue or '', filename, item.source_id]).casefold()
            if all(term in searchable for term in terms):
                items.append(item)
        if metadata_query:
            total = len(items)
            items = self._sort_documents(items, params)
            start = (params.page - 1) * params.page_size
            items = items[start:start + params.page_size]
        return LibraryListResponse(items=items, total=total, page=params.page, page_size=params.page_size)

    @staticmethod
    def _sort_documents(items, params: LibraryQuery):
        def value(item, name):
            return item[name] if isinstance(item, dict) else getattr(item, name)
        # Stable source identity resolves ties across pages in both directions.
        ordered = sorted(items, key=lambda item: (value(item, 'source_type'), value(item, 'source_id')))
        present = [item for item in ordered if value(item, params.sort_by) is not None]
        missing = [item for item in ordered if value(item, params.sort_by) is None]
        present.sort(key=lambda item: value(item, params.sort_by).casefold() if params.sort_by == 'title'
                     else value(item, params.sort_by), reverse=params.order == 'desc')
        return present + missing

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
