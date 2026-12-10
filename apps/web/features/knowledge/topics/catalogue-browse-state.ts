export type CatalogueBrowseState = {
  savedAt: number; limit: number; expanded: Record<string, boolean>;
  occurrence: string; scrollTop: number;
  rows: Record<string, { left: number; count: number }>;
};
const PREFIX = "shenzhi:topic-browse:";
const MAX_AGE = 30 * 60 * 1000;
type Storage = Pick<globalThis.Storage, "getItem" | "setItem" | "removeItem">;
export function saveCatalogueBrowse(storage: Storage, url: string, state: CatalogueBrowseState) {
  try { storage.setItem(PREFIX + url, JSON.stringify(state)); } catch { /* Storage is optional. */ }
}
export function takeCatalogueBrowse(storage: Storage, url: string, now = Date.now()): CatalogueBrowseState | null {
  try {
    const key = PREFIX + url;
    const raw = storage.getItem(key);
    storage.removeItem(key);
    if (!raw) return null;
    const value = JSON.parse(raw) as CatalogueBrowseState;
    if (!Number.isFinite(value.savedAt) || now - value.savedAt > MAX_AGE || now < value.savedAt ||
      !Number.isInteger(value.limit) || value.limit < 1 || value.limit > 10000 ||
      typeof value.occurrence !== "string" || !Number.isFinite(value.scrollTop) || value.scrollTop < 0 ||
      !value.expanded || !value.rows || typeof value.expanded !== "object" || typeof value.rows !== "object" ||
      Object.values(value.expanded).some(v => typeof v !== "boolean") ||
      Object.values(value.rows).some(v => !v || !Number.isFinite(v.left) || v.left < 0 || !Number.isInteger(v.count) || v.count < 0)) return null;
    return value;
  } catch { return null; }
}
