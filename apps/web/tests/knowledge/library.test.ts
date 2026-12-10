import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";
import { JsxEmit, ModuleKind, transpileModule } from "typescript";
import { READING_STATES } from "../../features/my-library/constants/folders";
import { getFolderAppearance } from "../../features/my-library/constants/folder-appearance";
import { ApiError } from "../../clients/backend/http";
import { fetchLibraryItems, updateLibraryFolders, updateLibraryReadingStatus, type LibraryItem } from "../../clients/backend/library";
import { privatePaperFileHref } from "../../clients/backend/private-papers";
import { paperHref } from "../../lib/navigation/paper";

test("unified library requests serialize every server-side query parameter and account precondition", async () => {
  const previous = globalThis.fetch;
  const captured: { url: URL; headers: Headers }[] = [];
  globalThis.fetch = async (input, init) => {
    captured.push({ url: new URL(String(input), "http://test"), headers: new Headers(init?.headers) });
    return new Response(JSON.stringify({ code: 0, data: { items: [], total: 0, page: 2, page_size: 50 } }));
  };
  try {
    const params = { page: 2, page_size: 50, source_type: "private_upload" as const, folder_id: 4,
      reading_status: "reading" as const, query: "A&B 中文", sort_by: "year" as const, order: "asc" as const };
    await fetchLibraryItems("user-a", params);
    assert.equal(captured[0].url.pathname, "/api/v1/library/items");
    assert.deepEqual(Object.fromEntries(captured[0].url.searchParams), Object.fromEntries(Object.entries(params).map(([key, value]) => [key, String(value)])));
    assert.equal(captured[0].headers.get("x-shenzhi-expected-user-id"), "user-a");
    await fetchLibraryItems("user-a");
    assert.equal(captured[1].url.search, "");
  } finally { globalThis.fetch = previous; }
});

test("unified mutations preserve source identity and opaque ids without sending presentation metadata", async () => {
  const previous = globalThis.fetch;
  const requests: { path: string; body: unknown; owner: string | null }[] = [];
  globalThis.fetch = async (input, init) => {
    requests.push({ path: String(input), body: JSON.parse(String(init?.body)), owner: new Headers(init?.headers).get("x-shenzhi-expected-user-id") });
    return new Response(JSON.stringify({ code: 0, data: { success: true } }));
  };
  try {
    const item = { source_type: "private_upload" as const, source_id: "7", title: "Private title" };
    await updateLibraryFolders("user-a", item, [4]);
    await updateLibraryReadingStatus("user-a", { source_type: "platform", source_id: "opaque/id:1?x=2" }, "read");
    assert.deepEqual(requests, [
      { path: "/api/v1/collections/items/folders", owner: "user-a", body: { source_type: "private_upload", source_id: "7", folder_ids: [4] } },
      { path: "/api/v1/collections/items/reading-status", owner: "user-a", body: { source_type: "platform", source_id: "opaque/id:1?x=2", reading_status: "read" } },
    ]);
  } finally { globalThis.fetch = previous; }
});

test("failed or cancelled library queries never fall back to legacy lists or fake data", async () => {
  const previous = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = async () => { calls++; return new Response(JSON.stringify({ code: 20004, message: "Unavailable" }), { status: 503 }); };
  try {
    await assert.rejects(fetchLibraryItems("user-a"), (error: unknown) => error instanceof ApiError && error.status === 503);
    assert.equal(calls, 1);
    const controller = new AbortController(); controller.abort();
    await assert.rejects(fetchLibraryItems("user-a", {}, controller.signal), (error: unknown) => error instanceof Error && error.name === "AbortError");
    assert.equal(calls, 1);
  } finally { globalThis.fetch = previous; }
});

type Element = { type: unknown; props: Record<string, unknown> };
const source = readFileSync("features/my-library/components/library-table.tsx", "utf8");

function renderLibrary(props: { title?: string; folderId?: number; readingStatus?: "reading"; platformOnly?: boolean } = {}) {
  const folders = [{ id: 2, name: "在读", system_key: "reading" }, { id: 4, name: "实验资料", system_key: null }, { id: 5, name: "NLP", system_key: null }];
  const items: LibraryItem[] = [
    { source_type: "platform", source_id: "7", title: "平台论文", authors: ["Author"], year: 2026, venue: "Venue", added_at: "2026-12-10T10:00:00Z", reading_status: "reading", folders: folders as LibraryItem["folders"], thumbnail_url: null, is_available: true },
    { source_type: "private_upload", source_id: "7", title: "Personal PDF", authors: [], year: null, venue: null, added_at: "2026-12-09T10:00:00Z", reading_status: "reading", folders: folders.slice(0, 2) as LibraryItem["folders"], thumbnail_url: null, is_available: true },
  ];
  const jsx = (type: unknown, elementProps: Record<string, unknown>): Element => ({ type, props: elementProps });
  const exported: Record<string, unknown> = {};
  let queryOptions: { queryKey: unknown[] } | undefined;
  const store = { identityKey: "user-a", folders: folders.map((folder) => ({ ...folder, is_default: folder.system_key !== null })) };
  const dependencies: Record<string, unknown> = {
    "react/jsx-runtime": { jsx, jsxs: jsx },
    "react": { useState: (initial: unknown) => [initial, () => {}], useEffect: () => {}, useLayoutEffect: () => {}, useRef: () => ({ current: null }) },
    "react-dom": { createPortal: (node: unknown) => node },
    "next/link": { __esModule: true, default: "Link" },
    "lucide-react": Object.fromEntries(["ChevronDown", "FileText", "Layers", "LockKeyhole", "MoreHorizontal", "Plus", "Search", "X"].map((name) => [name, name])),
    "@tanstack/react-query": { useQuery: (options: { queryKey: unknown[] }) => { queryOptions = options; return { data: { items, total: 42 }, isFetching: false, isPending: false, isError: false }; } },
    "@/clients/backend/http": { ApiError },
    "@/clients/backend/library": {},
    "../constants/folders": { READING_STATES },
    "../constants/folder-appearance": { getFolderAppearance },
    "./library-select": { LibrarySelect: "Select" },
    "@/clients/backend/private-papers": { privatePaperFileHref },
    "@/components/auth/auth-provider": { useAuth: () => ({ openLogin: () => {} }) },
    "@/components/common/paper-thumbnail": { PaperThumbnail: "Thumbnail" },
    "@/components/ui/button": { Button: "Button" },
    "@/features/knowledge/interactions/use-interaction-identity": { useInteractionIdentity: () => ({ identityKey: "user-a", isSessionPending: false }) },
    "@/features/knowledge/interactions/use-refresh-paper-interaction": { useRefreshPaperInteraction: () => () => {} },
    "@/lib/navigation/paper": { paperHref },
    "@/lib/utils": { cn: (...values: unknown[]) => values.filter(Boolean).join(" ") },
    "@/stores/collections": { useCollections: Object.assign(() => store, { getState: () => store }) },
  };
  runInNewContext(transpileModule(source, { compilerOptions: { module: ModuleKind.CommonJS, jsx: JsxEmit.ReactJSX } }).outputText,
    { exports: exported, require: (name: string) => { assert.ok(name in dependencies, `unexpected import ${name}`); return dependencies[name]; } });
  const component = exported.LibraryTable as (props: object) => Element;
  const tree = component(props);
  const nodes: Element[] = [], words: string[] = [];
  const visit = (value: unknown) => {
    if (Array.isArray(value)) { value.forEach(visit); return; }
    if (typeof value === "string" || typeof value === "number") { words.push(String(value)); return; }
    if (value && typeof value === "object" && "props" in value) { const node = value as Element; nodes.push(node); visit(node.props.children); }
  };
  visit(tree);
  return { nodes, text: words.join(""), params: queryOptions!.queryKey[2] as Record<string, unknown> };
}

test("mixed-source rows keep private file links and lock indicators, with backend totals and folder labels", () => {
  const rendered = renderLibrary();
  assert.equal(rendered.nodes.filter((node) => node.type === "article").length, 2);
  assert.match(rendered.text, /共 42 篇文献/);
  assert.match(rendered.text, /平台收藏/);
  assert.match(rendered.text, /个人上传/);
  assert.match(rendered.text, /实验资料 · NLP/);
  assert.ok(rendered.nodes.some((node) => node.type === "LockKeyhole" && node.props["aria-label"] === "仅自己可见"));
  assert.ok(rendered.nodes.some((node) => node.type === "a" && node.props.href === "/api/v1/private-papers/7/file" && node.props.target === "_blank"));
  assert.ok(rendered.nodes.some((node) => node.type === "Link" && String(node.props.href).startsWith("/papers/7")));
});

test("all, reading and custom-folder views share server queries and follow source-column rules", () => {
  const all = renderLibrary();
  assert.equal(all.params.folder_id, undefined); assert.equal(all.params.reading_status, undefined);
  const reading = renderLibrary({ readingStatus: "reading" });
  assert.equal(reading.params.reading_status, "reading"); assert.equal(reading.params.folder_id, undefined);
  assert.match(reading.text, /实验资料 · NLP/);
  const folder = renderLibrary({ folderId: 4 });
  assert.equal(folder.params.folder_id, 4);
  assert.doesNotMatch(folder.text, /实验资料|NLP/);
  assert.match(folder.text, /平台收藏/); assert.match(folder.text, /个人上传/);
  assert.equal(renderLibrary({ platformOnly: true }).params.source_type, "platform");
});
