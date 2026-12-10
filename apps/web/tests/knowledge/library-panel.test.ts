import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";
import { JsxEmit, ModuleKind, transpileModule } from "typescript";
import { READING_STATES } from "../../features/my-library/constants/folders";
import { getFolderAppearance } from "../../features/my-library/constants/folder-appearance";

type Element = { type: unknown; props: Record<string, unknown> };
type QueryOptions = {
  queryKey: unknown[];
  enabled: boolean;
  queryFn: (context: { signal?: AbortSignal }) => unknown;
  select: (data: { total: number }) => number;
};
const source = readFileSync("features/my-library/components/library-panel.tsx", "utf8");

function renderPanel({ userId = "user-a", storeIdentity = userId, pending = false, failed = false, likes = 9 }: {
  userId?: string; storeIdentity?: string; pending?: boolean; failed?: boolean; likes?: number;
} = {}) {
  const queries: QueryOptions[] = [];
  const requests: unknown[][] = [];
  const store = { identityKey: storeIdentity, folders: [], loading: false };
  const jsx = (type: unknown, props: Record<string, unknown>): Element => ({ type, props });
  const exported: Record<string, unknown> = {};
  const dependencies: Record<string, unknown> = {
    "react/jsx-runtime": { jsx, jsxs: jsx },
    "react": { useState: (value: unknown) => [value, () => {}], useEffect: () => {} },
    "@tanstack/react-query": { useQuery: (options: QueryOptions) => {
      queries.push(options);
      const params = options.queryKey[2] as { source_type?: string };
      const total = options.queryKey[0] === "my-likes" ? likes : params.source_type === "platform" ? 17 : 24;
      return { data: options.select({ total }), isError: failed };
    } },
    "lucide-react": Object.fromEntries(["Bookmark", "BookOpen", "CircleCheck", "FileText", "Folder", "History", "LoaderCircle", "Network", "PanelLeftClose", "PanelLeftOpen", "Plus", "Star", "ThumbsUp", "X"].map((name) => [name, name])),
    "@/clients/backend/http": {},
    "@/clients/backend/interactions": { fetchMyLikes: (...args: unknown[]) => { requests.push(["likes", ...args]); } },
    "@/clients/backend/library": { fetchLibraryItems: (...args: unknown[]) => { requests.push(["library", ...args]); } },
    "@/components/auth/auth-provider": { useAuth: () => ({ session: userId ? { user: { id: userId } } : null, isPending: pending }) },
    "@/components/ui/button": { Button: "Button" },
    "@/features/knowledge/interactions/use-refresh-paper-interaction": { useRefreshPaperInteraction: () => () => {} },
    "@/lib/utils": { cn: (...values: unknown[]) => values.filter(Boolean).join(" ") },
    "@/stores/collections": { useCollections: (selector?: (value: typeof store) => unknown) => selector ? selector(store) : store },
    "@/components/common/feature-availability-provider": { FeatureNavigationLink: "Link" },
    "./collection-picker": { FolderMoreButton: "FolderMoreButton" },
    "../constants/folders": { READING_STATES },
    "../constants/folder-appearance": { getFolderAppearance },
    "./folder-appearance-picker": { FolderAppearancePicker: "AppearancePicker" },
  };
  runInNewContext(transpileModule(source, { compilerOptions: { module: ModuleKind.CommonJS, jsx: JsxEmit.ReactJSX } }).outputText,
    { exports: exported, require: (name: string) => { assert.ok(name in dependencies, `unexpected import ${name}`); return dependencies[name]; } });
  const tree = (exported.LibraryPanel as (props: object) => Element)({ allActive: true, historyActive: false, interactionTab: null, selectedFolderId: null });
  const text = (value: unknown): string => Array.isArray(value) ? value.map(text).join("")
    : value && typeof value === "object" && "props" in value ? text((value as Element).props.children)
    : typeof value === "string" || typeof value === "number" ? String(value) : "";
  const buttons: string[] = [];
  const visit = (value: unknown) => {
    if (Array.isArray(value)) { value.forEach(visit); return; }
    if (value && typeof value === "object" && "props" in value) {
      const node = value as Element;
      if (node.type === "button") buttons.push(text(node));
      visit(node.props.children);
    }
  };
  visit(tree);
  return { queries, requests, buttons };
}

test("library navigation uses unfiltered server totals and source-specific counts", () => {
  const rendered = renderPanel();
  assert.ok(rendered.buttons.includes("全部文献24"));
  assert.ok(rendered.buttons.includes("已收藏17"));
  assert.ok(rendered.buttons.includes("已点赞9"));
  for (const query of rendered.queries) {
    assert.equal(query.enabled, true);
    assert.equal(query.queryKey[1], "user-a");
    query.queryFn({});
  }
  assert.deepEqual(JSON.parse(JSON.stringify(rendered.requests)), [
    ["library", "user-a", { page: 1, page_size: 1 }, null],
    ["library", "user-a", { page: 1, page_size: 1, source_type: "platform" }, null],
    ["likes", "user-a", 1, 1],
  ]);
  assert.ok(renderPanel({ likes: 0 }).buttons.includes("已点赞0"));
});

test("navigation hides counts during identity changes and query failures", () => {
  for (const context of [{ userId: "" }, { pending: true }, { userId: "user-b", storeIdentity: "user-a" }]) {
    const rendered = renderPanel(context);
    assert.ok(rendered.queries.every((query) => !query.enabled));
    assert.ok(rendered.buttons.includes("全部文献—"));
    assert.ok(rendered.buttons.includes("已收藏—"));
    assert.ok(rendered.buttons.includes("已点赞—"));
  }
  const failed = renderPanel({ failed: true });
  assert.ok(failed.buttons.includes("全部文献—"));
  assert.ok(failed.buttons.includes("已收藏—"));
  assert.ok(failed.buttons.includes("已点赞—"));
});
