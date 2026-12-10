"""Bounded multi-source paper recall and explainable content ranking."""

import asyncio
import logging
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update

from app.core.database import session_scope
from app.core.errors import BusinessError
from app.core.time import utc_now
from app.models.collections import CollectionFolderRow, CollectionItemRow
from app.models.discovery_pool import DiscoveryPoolPaperRow
from app.models.interactions import PaperLikeRow
from app.models.recommendation import RecommendationSnapshotRow
from app.models.stats import PaperStatDailyRow, StatsSnapshotRunRow
from app.schemas.knowledge import KnowledgeSearchRequest, PaperSearchResult
from app.schemas.discovery import DiscoveryPaper
from app.services.discovery import HomeDiscoveryService, load_discovery_snapshot
from app.services.home_feed import config as feed_config
from app.services.home_feed.composer import compose
from app.services.home_feed.rules import admit
from app.services.knowledge.service import KnowledgeService, KnowledgeServiceError
from app.services.recommendation import config
from app.services.recommendation.config import (
    ALGORITHM_VERSION,
    MAX_RECALL_QUERIES,
    RANK_WEIGHTS,
    RECALL_PER_SOURCE,
)
from app.services.recommendation.profile import UserProfileService, _token

logger = logging.getLogger(__name__)


def _fallback_papers() -> dict[str, DiscoveryPaper]:
    try:
        return {candidate.paper.id: candidate.paper for candidate in load_discovery_snapshot().items}
    except Exception:  # noqa: BLE001 - fallback cards are skipped instead of failing the page
        return {}


@dataclass
class Candidate:
    paper: dict
    subjects: list[str]
    keywords: list[str]
    sources: set[str]
    keyword_recall_match: float = 0.0


def _affinity(features: list[str], interests: dict[str, float]) -> float | None:
    if not features or not interests:
        return None
    return max((interests.get(_token(feature), 0.0) for feature in features), default=0.0)


def _popularity_reason(popularity: float | None) -> str | None:
    return '近期受到平台用户关注' if popularity is not None and popularity > 0 else None


def _rank(
    candidate: Candidate, profile: dict, popularity: float | None, year: int,
) -> tuple[float, str | None]:
    topics = {
        key: 0.6 * profile['long_topics'].get(key, 0) + 0.4 * profile['short_topics'].get(key, 0)
        for key in profile['long_topics'].keys() | profile['short_topics'].keys()
    }
    keywords = {
        key: 0.6 * profile['long_keywords'].get(key, 0) + 0.4 * profile['short_keywords'].get(key, 0)
        for key in profile['long_keywords'].keys() | profile['short_keywords'].keys()
    }
    follows = {_token(value) for value in profile['explicit_subjects']}
    direct_keyword_match = _affinity(candidate.keywords, keywords)
    features = {
        'topic_affinity': _affinity(candidate.subjects, topics),
        'keyword_match': max(direct_keyword_match or 0.0, candidate.keyword_recall_match)
            if keywords else None,
        'explicit_follow_match': (
            float(any(_token(value) in follows for value in candidate.subjects))
            if candidate.subjects and follows else None
        ),
        'popularity_score': popularity,
        'freshness_score': max(0.0, 1.0 - max(0, year - candidate.paper['year']) / 10)
            if candidate.paper.get('year') else None,
    }
    available = {key: value for key, value in features.items() if value is not None}
    denominator = sum(RANK_WEIGHTS[key] for key in available)
    score = sum(RANK_WEIGHTS[key] * value for key, value in available.items()) / denominator if denominator else 0.0
    has_personal_match = any((features[key] or 0) > 0 for key in (
        'topic_affinity', 'keyword_match', 'explicit_follow_match',
    ))
    if profile['has_history'] and not has_personal_match:
        score = min(score, 0.15)
    if features['explicit_follow_match']:
        reason = '与你关注的主题相匹配'
    elif features['topic_affinity'] and features['topic_affinity'] > 0:
        reason = '与你的研究主题相关'
    elif candidate.keyword_recall_match > (direct_keyword_match or 0):
        reason = '与你近期搜索的方向相关'
    elif features['keyword_match'] and features['keyword_match'] > 0:
        reason = '与你关注的论文关键词相关'
    else:
        # Without a real signal the card shows no reason instead of a generic label.
        reason = _popularity_reason(popularity)
    return round(score, 6), reason


class CandidateRecallService:
    """Personal candidates only; RecommendationService composes them with the shared sources."""

    def __init__(self, knowledge: KnowledgeService | None = None):
        self.knowledge = knowledge or KnowledgeService()

    async def recall(self, profile: dict, *, year: int | None = None) -> list[Candidate]:
        """Personal candidates; with `year`, only papers from the year the home feed shows.

        Knowledge images exist almost only for the home year, so unbounded
        retrieval would mostly return papers the image-only home feed drops.
        """
        candidates: dict[str, Candidate] = {}
        followed = [('followed_topic', subject) for subject in profile['explicit_subjects']]
        combined = {
            key: 0.6 * profile['long_topics'].get(key, 0) + 0.4 * profile['short_topics'].get(key, 0)
            for key in profile['long_topics'].keys() | profile['short_topics'].keys()
        }
        inferred = [('inferred_topic', topic) for topic, score in sorted(
            combined.items(), key=lambda item: (-item[1], item[0]),
        ) if score > 0]
        combined_keywords = {
            key: 0.6 * profile['long_keywords'].get(key, 0) + 0.4 * profile['short_keywords'].get(key, 0)
            for key in profile['long_keywords'].keys() | profile['short_keywords'].keys()
        }
        keywords = [('keyword', keyword) for keyword, score in sorted(
            combined_keywords.items(), key=lambda item: (-item[1], item[0]),
        ) if score > 0]
        selected: list[tuple[str, str]] = []
        seen_queries: set[tuple[str, str]] = set()
        prioritized = followed[:2] + inferred[:1] + keywords[:1] + followed[2:] + inferred[1:] + keywords[1:]
        for kind, value in prioritized:
            marker = ('subject' if kind != 'keyword' else 'keyword', _token(value))
            if marker not in seen_queries:
                selected.append((kind, value))
                seen_queries.add(marker)
            if len(selected) == MAX_RECALL_QUERIES:
                break

        async def fetch(kind: str, value: str) -> tuple[str, str, list[PaperSearchResult]]:
            try:
                if kind == 'keyword':
                    result = await asyncio.wait_for(self.knowledge.search(KnowledgeSearchRequest(
                        query=value, topK=RECALL_PER_SOURCE, yearFrom=year, yearTo=year,
                    )), timeout=config.RECALL_TIMEOUT_SECONDS)
                    return kind, value, result.results
                # Subject search has no year filter: over-fetch, then keep the home year.
                result = await asyncio.wait_for(self.knowledge.search_by_subject(
                    value, limit=RECALL_PER_SOURCE * (config.SUBJECT_YEAR_OVERFETCH if year else 1),
                ), timeout=config.RECALL_TIMEOUT_SECONDS)
                papers = [paper for paper in result.results if year is None or paper.year == year]
                return kind, value, papers[:RECALL_PER_SOURCE]
            except (KnowledgeServiceError, TimeoutError):
                return kind, value, []
            except Exception as error:  # noqa: BLE001 - one source must not sink the others
                # Unexpected adapter/contract failures are isolated per source.
                # Log only the type: the recall value can be a private search query.
                logger.warning('Recommendation recall source failed (%s, %s)', kind, type(error).__name__)
                return kind, value, []

        for kind, value, papers in await asyncio.gather(*(fetch(kind, value) for kind, value in selected)):
            for position, paper in enumerate(papers):
                entry = candidates.get(paper.id)
                if entry is None:
                    entry = Candidate(paper={
                        'id': paper.id, 'title': paper.title, 'abstract': paper.abstract or '',
                        'authors': paper.authors, 'year': paper.year,
                        'venue': paper.venue, 'pdf_url': None, 'thumbnail_url': None,
                        # Knowledge image id; the web layer resolves it to the image proxy.
                        'image_id': paper.image_id,
                        'keywords': paper.keywords, 'subjects': paper.subjects,
                        'topics': paper.topics,
                    }, subjects=paper.subjects, keywords=paper.keywords, sources=set())
                    candidates[paper.id] = entry
                elif not entry.paper['topics']:
                    entry.paper['topics'] = paper.topics
                entry.sources.add(kind)
                if kind == 'keyword':
                    # Retrieval for an interest query is evidence even when
                    # upstream metadata omits the exact keyword phrase.
                    interest = combined_keywords.get(_token(value), 0.0)
                    entry.keyword_recall_match = max(
                        entry.keyword_recall_match, interest / (1 + position * 0.1),
                    )
        return list(candidates.values())


@dataclass
class _Snapshot:
    request_id: UUID
    items: list[dict]
    complete: bool
    version: str


# One feed entry before it is stored: the paper, its card reason and its attribution.
FeedEntry = tuple[DiscoveryPaper, str | None, list[str]]


class RecommendationService:
    """The signed-in home feed: one snapshot per visit, paged by cursor.

    The first page is the day's shared home list, so it never waits for the
    knowledge base. The personal feed (recall, ranking and composition with the
    shared sources) is built when the next page is requested, without the
    papers already shown, and appended to the same snapshot. The snapshot keeps
    only ids and attribution; each page resolves paper content from the pool,
    the packaged fallback, or a stored copy for papers found in neither.
    """

    def __init__(
        self, profiles: UserProfileService | None = None,
        recall: CandidateRecallService | None = None,
        discovery: HomeDiscoveryService | None = None,
    ):
        self.profiles = profiles or UserProfileService()
        self.recall = recall or CandidateRecallService()
        self.discovery = discovery or HomeDiscoveryService()

    async def page(self, user_id: str, *, limit: int, cursor: str | None = None) -> dict:
        if cursor is None:
            snapshot, offset = await self._start(user_id, limit), 0
        else:
            try:
                raw_id, raw_offset = cursor.split(':', 1)
                request_id, offset = UUID(raw_id), int(raw_offset)
            except (ValueError, TypeError) as error:
                raise BusinessError(20001, '推荐分页游标无效', 400) from error
            snapshot = await self._load(user_id, request_id)
            if not snapshot.complete and offset == len(snapshot.items):
                snapshot = await self._complete(user_id, snapshot)
        items = snapshot.items
        if offset < 0 or offset > len(items):
            raise BusinessError(20001, '推荐分页游标无效', 400)
        end = min(offset + limit, len(items))
        has_more = end < len(items) or not snapshot.complete
        return {
            'items': await self._hydrate(items[offset:end], snapshot.request_id),
            'next_cursor': f'{snapshot.request_id}:{end}' if has_more else None,
            'has_more': has_more, 'request_id': str(snapshot.request_id),
            'total': len(items), 'algorithm_version': snapshot.version,
        }

    async def _load(self, user_id: str, request_id: UUID) -> _Snapshot:
        async with session_scope() as session:
            row = await session.get(RecommendationSnapshotRow, request_id)
            # Purged, expired and other accounts' snapshots look identical.
            # Same stale-cursor contract as platform stats: 409 means this
            # cursor cannot be retried and the client restarts at page one.
            if row is None or row.user_id != user_id or row.expires_at <= utc_now():
                raise BusinessError(20001, '推荐列表已过期，请刷新后重新浏览', 409)
            return _Snapshot(row.request_id, row.items, row.complete, row.algorithm_version)

    async def _start(self, user_id: str, limit: int) -> _Snapshot:
        today = self.discovery.today()
        entries = await self._shared_first_page(user_id, today, limit)
        # Without a shared list the personal feed is the only content: build it now.
        complete = not entries
        if complete:
            entries = await self._personal_feed(user_id, today, shown=set())
        request_id, now = uuid4(), utc_now()
        items = await self._pack(entries, first_rank=1)
        async with session_scope() as session:
            session.add(RecommendationSnapshotRow(
                request_id=request_id, user_id=user_id,
                algorithm_version=ALGORITHM_VERSION, created_at=now,
                expires_at=now + timedelta(hours=1), items=items, complete=complete,
            ))
            await session.execute(delete(RecommendationSnapshotRow).where(
                RecommendationSnapshotRow.user_id == user_id,
                RecommendationSnapshotRow.expires_at < now,
            ))
        return _Snapshot(request_id, items, complete, ALGORITHM_VERSION)

    async def _complete(self, user_id: str, snapshot: _Snapshot) -> _Snapshot:
        shown = {item['id'] for item in snapshot.items}
        entries = await self._personal_feed(user_id, self.discovery.today(), shown=shown)
        entries = entries[:feed_config.FEED_LIMIT - len(snapshot.items)]
        items = snapshot.items + await self._pack(entries, first_rank=len(snapshot.items) + 1)
        async with session_scope() as session:
            # A concurrent request (a retry, another tab) may have completed it first; its list wins.
            stored = await session.scalar(
                update(RecommendationSnapshotRow)
                .where(RecommendationSnapshotRow.request_id == snapshot.request_id,
                       RecommendationSnapshotRow.complete.is_(False))
                .values(items=items, complete=True)
                .returning(RecommendationSnapshotRow.items),
            )
            if stored is None:
                stored = await session.scalar(select(RecommendationSnapshotRow.items).where(
                    RecommendationSnapshotRow.request_id == snapshot.request_id,
                ))
        if stored is None:
            raise BusinessError(20001, '推荐列表已过期，请刷新后重新浏览', 409)
        return _Snapshot(snapshot.request_id, stored, True, snapshot.version)

    async def _shared_first_page(self, user_id: str, today, limit: int) -> list[FeedEntry]:
        """The day's shared home list without the user's own likes and collections."""
        try:
            papers = list((await self.discovery.list_for(today)).papers)
        except Exception as error:  # noqa: BLE001 - the personal feed is built instead
            logger.warning('Shared home list unavailable for recommendations (%s)', type(error).__name__)
            return []
        excluded, popularity = await self._account_and_popularity(user_id, [paper.id for paper in papers])
        return [
            (paper, _popularity_reason(popularity.get(paper.id)), [paper.source])
            for paper in papers if paper.id not in excluded
        ][:limit]

    async def _personal_feed(self, user_id: str, today, *, shown: set[str]) -> list[FeedEntry]:
        """Personal picks composed with the shared sources, without papers already shown."""
        profile = await self.profiles.get(user_id)
        shared = await self._shared_sources(today)
        years = Counter(paper.year for papers in shared.values() for paper in papers)
        candidates = await self.recall.recall(profile, year=years.most_common(1)[0][0] if years else today.year)
        excluded, popularity = await self._account_and_popularity(
            user_id,
            [item.paper['id'] for item in candidates] + [paper.id for papers in shared.values() for paper in papers],
        )
        excluded |= shown
        current_year = utc_now().year
        scored = []
        admitted: dict[str, DiscoveryPaper] = {}
        for candidate in candidates:
            paper_id = candidate.paper['id']
            if paper_id in excluded:
                continue
            # Rule B: the same admission every home source passes (displayable image included).
            paper, _reason = admit(candidate.paper)
            if paper is None:
                continue
            admitted[paper_id] = paper
            score, reason = _rank(candidate, profile, popularity.get(paper_id), current_year)
            scored.append((score, candidate, reason))
        scored.sort(key=lambda item: (-item[0], item[1].paper['id']))
        top = self._diversify(scored)[:config.PERSONAL_RECOMMENDATION_LIMIT]
        attribution = {
            candidate.paper['id']: (reason, sorted(candidate.sources)) for _score, candidate, reason in top
        }
        composed = compose({
            'personal': [admitted[candidate.paper['id']] for _score, candidate, _reason in top],
            **{name: [paper for paper in papers if paper.id not in excluded] for name, papers in shared.items()},
        }, feed_config.SIGNED_IN_QUOTAS)
        try:
            composed = self.discovery.with_fallback(composed, today)
        except Exception as error:  # noqa: BLE001 - an empty feed sends the client to anonymous discovery
            logger.warning('Home fallback unavailable for recommendations (%s)', type(error).__name__)
        return [
            (paper, *attribution[paper.id]) if paper.source == 'personal'
            else (paper, _popularity_reason(popularity.get(paper.id)), [paper.source])
            for paper in composed if paper.id not in shown
        ]

    @staticmethod
    async def _pack(entries: list[FeedEntry], *, first_rank: int) -> list[dict]:
        """Store ids and attribution; keep a paper copy only when the pool cannot resolve it later."""
        resolvable = {paper.id for paper, _reason, _sources in entries if paper.source != 'fallback'}
        if resolvable:
            async with session_scope() as session:
                resolvable = set(await session.scalars(select(DiscoveryPoolPaperRow.paper_id).where(
                    DiscoveryPoolPaperRow.paper_id.in_(resolvable),
                )))
        items = []
        for rank, (paper, reason, sources) in enumerate(entries, first_rank):
            item = {'id': paper.id, 'rank': rank, 'source': paper.source, 'reason': reason, 'sources': sources}
            if paper.source != 'fallback' and paper.id not in resolvable:
                item['paper'] = paper.model_dump(mode='json', exclude={'source'})
            elif paper.source == 'personal' and paper.topics:
                # Live recall can have topics before the next offline pool sync.
                item['topics'] = [topic.model_dump(mode='json', by_alias=True) for topic in paper.topics]
            items.append(item)
        return items

    @staticmethod
    async def _hydrate(items: list[dict], request_id: UUID) -> list[dict]:
        """Resolve one page of stored items to full cards; a paper gone from every store is skipped."""
        pooled = [item['id'] for item in items if 'paper' not in item and item.get('source') != 'fallback']
        papers: dict[str, DiscoveryPaper] = {}
        if pooled:
            async with session_scope() as session:
                for row in await session.scalars(select(DiscoveryPoolPaperRow).where(
                    DiscoveryPoolPaperRow.paper_id.in_(pooled),
                )):
                    if (paper := admit(row.paper_fields())[0]) is not None:
                        papers[paper.id] = paper
        fallback = _fallback_papers() if any(item.get('source') == 'fallback' for item in items) else {}
        cards = []
        for item in items:
            if 'paper' in item:
                paper = DiscoveryPaper.model_validate(item['paper'])
            elif 'title' in item:
                # Snapshots written before compact storage carried the whole paper.
                paper = DiscoveryPaper.model_validate({key: value for key, value in item.items()
                                                        if key in DiscoveryPaper.model_fields})
            else:
                paper = (fallback if item.get('source') == 'fallback' else papers).get(item['id'])
            if paper is None:
                continue
            fields = paper.model_dump(mode='json', by_alias=True)
            if item.get('topics') and not fields['topics']:
                fields['topics'] = item['topics']
            cards.append({
                **fields, 'source': item.get('source'),
                'reason': item.get('reason'), 'sources': item.get('sources', []),
                'request_id': str(request_id), 'rank': item['rank'],
            })
        return cards

    async def _shared_sources(self, today) -> dict[str, list[DiscoveryPaper]]:
        try:
            return await self.discovery.shared_sources(today)
        except Exception as error:  # noqa: BLE001 - personal picks stay usable
            logger.warning('Shared home sources unavailable for recommendations (%s)', type(error).__name__)
            return {}

    @staticmethod
    def _diversify(scored: list[tuple[float, Candidate, str]]) -> list[tuple[float, Candidate, str]]:
        counts: dict[str, int] = defaultdict(int)
        remaining = list(scored)
        selected: list[tuple[float, Candidate, str]] = []
        while remaining:
            best_score, best_candidate, _ = remaining[0]
            best_topic = _token(best_candidate.subjects[0]) if best_candidate.subjects else ''
            choice = 0
            if best_topic and counts[best_topic] >= 4:
                for index, (score, candidate, _) in enumerate(remaining[1:], 1):
                    primary = _token(candidate.subjects[0]) if candidate.subjects else ''
                    if score < best_score * 0.8:
                        break
                    if primary and primary != best_topic and counts[primary] < 4:
                        choice = index
                        break
            item = remaining.pop(choice)
            primary = _token(item[1].subjects[0]) if item[1].subjects else ''
            if primary:
                counts[primary] += 1
            selected.append(item)
        return selected

    @staticmethod
    async def _account_and_popularity(user_id: str, paper_ids: list[str]) -> tuple[set[str], dict[str, float]]:
        if not paper_ids:
            return set(), {}
        async with session_scope() as session:
            liked = set(await session.scalars(select(PaperLikeRow.paper_id).where(
                PaperLikeRow.user_id == user_id, PaperLikeRow.paper_id.in_(paper_ids),
            )))
            collected = set(await session.scalars(select(CollectionItemRow.source_id).join(
                CollectionFolderRow, CollectionFolderRow.id == CollectionItemRow.folder_id,
            ).where(CollectionFolderRow.user_id == user_id, CollectionItemRow.source_type == 'platform',
                    CollectionFolderRow.system_key.is_(None), CollectionItemRow.source_id.in_(paper_ids))))
            latest = await session.scalar(select(func.max(StatsSnapshotRunRow.snapshot_date)).where(
                StatsSnapshotRunRow.status == 'completed',
            ))
            rows = [] if latest is None else list(await session.execute(select(
                PaperStatDailyRow.paper_id,
                PaperStatDailyRow.collector_count,
                PaperStatDailyRow.like_count,
            ).where(PaperStatDailyRow.snapshot_date == latest, PaperStatDailyRow.paper_id.in_(paper_ids))))
        counts = {paper_id: collectors + likes for paper_id, collectors, likes in rows}
        peak = max(counts.values(), default=0)
        popularity = {paper_id: count / peak for paper_id, count in counts.items()} if peak else {}
        return liked | collected, popularity
