"use client";

import {
  fetchDiscoveryPapers,
  type DiscoverySort,
  type DiscoveryPaperDto,
  type DiscoveryPaperPageDto,
} from "../../../clients/backend/discovery";
import type { FeedPaper } from "../../../types";
import { ApiError } from "../../../clients/backend/http";
import { getPaperThumbnailUrl } from "../../../lib/paper-thumbnail";
import {
  formatPaperAuthors,
  formatPaperYear,
  pickPaperTagLabels,
  pickPaperTopics,
} from "../../knowledge/papers/paper-card-model";
import { fetchRecommendationPapers } from "../../../clients/backend/recommendations";

export const DISCOVERY_PAGE_SIZE = 12;

export function mapDiscoveryPaper(item: Omit<DiscoveryPaperDto, "year"> & { year: number | null }): FeedPaper {
  return {
    id: item.id,
    date: formatPaperYear(item.year),
    venue: item.venue?.trim() || "预印本",
    authors: formatPaperAuthors(item.authors),
    authorNames: item.authors,
    title: item.title,
    abstract: item.abstract,
    topics: pickPaperTopics(item.topics),
    tags: pickPaperTagLabels(item.keywords, item.subjects),
    // Packaged fallback papers keep their static thumbnail; every other source uses the knowledge image.
    thumbnailUrl: item.thumbnail_url ?? getPaperThumbnailUrl(item.image_id),
  };
}

export interface DiscoveryFeedPage {
  items: FeedPaper[];
  nextCursor: string | null;
  hasMore: boolean;
  /** Discovery list id, or the recommendation request id. */
  listId: string;
  total: number;
  /** Which feed produced this page; a recommendation feed never continues as discovery. */
  source?: "recommendation" | "discovery";
}

export type HomeFeedMode = "browse" | "recommendation";

export async function fetchDiscoveryFeedPage(
  cursor: string | null,
  sort: DiscoverySort = "latest",
): Promise<DiscoveryFeedPage> {
  const response: DiscoveryPaperPageDto = await fetchDiscoveryPapers(cursor, DISCOVERY_PAGE_SIZE, sort);
  return {
    items: response.items.map(mapDiscoveryPaper),
    nextCursor: response.next_cursor,
    hasMore: response.has_more,
    listId: response.list_id,
    total: response.total,
  };
}

const DISCOVERY_CURSOR_PREFIX = "discovery:";

/**
 * The list behind a cursor is gone (recommendation snapshot expired, or the
 * day's discovery list was replaced); only a restart from page one can recover.
 */
export class HomeFeedExpiredError extends Error {
  constructor(readonly feed: "recommendation" | "discovery") {
    super(feed === "recommendation" ? "推荐列表已过期，请刷新后重新浏览" : "论文列表已更新，请刷新后重新浏览");
    this.name = "HomeFeedExpiredError";
  }
}

/** Both feeds answer a stale cursor with 409 / 20001. */
function isStaleCursor(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409 && error.code === 20001;
}

async function homeDiscoveryPage(cursor: string | null, sort: DiscoverySort): Promise<DiscoveryFeedPage> {
  let page: DiscoveryFeedPage;
  try {
    page = await fetchDiscoveryFeedPage(cursor, sort);
  } catch (error) {
    if (isStaleCursor(error)) throw new HomeFeedExpiredError("discovery");
    throw error;
  }
  return {
    ...page,
    nextCursor: page.nextCursor ? `${DISCOVERY_CURSOR_PREFIX}${page.nextCursor}` : null,
    source: "discovery",
  };
}

async function recommendationPage(cursor: string | null, userId: string): Promise<DiscoveryFeedPage> {
  const page = await fetchRecommendationPapers(cursor, userId, DISCOVERY_PAGE_SIZE);
  return {
    items: page.items.map((item) => ({
      ...mapDiscoveryPaper(item),
      recommendationRequestId: item.request_id,
      recommendationRank: item.rank,
    })),
    nextCursor: page.next_cursor,
    hasMore: page.has_more,
    listId: page.request_id,
    total: page.total,
    source: "recommendation",
  };
}

/**
 * 首页 Feed：浏览模式走全局发现；推荐模式对登录用户走个性化推荐，匿名用户沿用全局发现。
 *
 * 只有第一页可以降级为全局发现：此时列表尚未开始，整份列表都来自发现 Feed，
 * 后续游标带 `discovery:` 前缀继续发现分页。推荐分页一旦开始，后续页失败必须
 * 抛出，由 useInfiniteQuery 保留已加载页面并重试同一游标；绝不能把发现第一页
 * 当作推荐下一页返回，否则会重复、跳页或让列表重新开始。
 */
export async function fetchHomeFeedPage(
  cursor: string | null,
  userId: string | null,
  sort: DiscoverySort = "latest",
  mode: HomeFeedMode = "recommendation",
): Promise<DiscoveryFeedPage> {
  if (mode === "browse" || !userId || cursor?.startsWith(DISCOVERY_CURSOR_PREFIX)) {
    return homeDiscoveryPage(cursor?.startsWith(DISCOVERY_CURSOR_PREFIX)
      ? cursor.slice(DISCOVERY_CURSOR_PREFIX.length)
      : null, sort);
  }
  if (cursor === null) {
    try {
      const page = await recommendationPage(null, userId);
      if (page.items.length > 0) return page;
    } catch {
      // Fall through: an unavailable or empty first recommendation page keeps discovery usable.
    }
    return homeDiscoveryPage(null, sort);
  }
  try {
    return await recommendationPage(cursor, userId);
  } catch (error) {
    if (isStaleCursor(error)) throw new HomeFeedExpiredError("recommendation");
    throw error;
  }
}
