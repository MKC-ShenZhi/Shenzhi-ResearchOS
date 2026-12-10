"use client";

import { useState } from "react";
import { useAuth } from "@/components/auth/auth-provider";
import { LibraryPanel } from "@/features/knowledge/papers/components/library-panel";
import { LibraryTable } from "@/features/knowledge/papers/components/library-table";
import { ReadingHistory } from "@/features/knowledge/papers/components/reading-history";
import { SavedInteractions, type SavedInteractionsTab } from "@/features/knowledge/papers/components/saved-interactions";
import { useCollections } from "@/stores/collections";

type LibraryView = "all" | "history" | SavedInteractionsTab | number;

/** All, reading-state and custom-folder views share the same library query. */
export function KnowledgePapersPage() {
  const { session, isPending } = useAuth();
  const identityKey = isPending ? "pending" : session?.user?.id ?? "anonymous";
  const [view, setView] = useState<LibraryView>("all");
  const collectionState = useCollections();
  const folders = !isPending && collectionState.identityKey === (session?.user?.id ?? null)
    ? collectionState.folders : [];
  const selectedFolder = typeof view === "number" ? folders.find((folder) => folder.id === view) : undefined;
  const allActive = view === "all" || (typeof view === "number" && !selectedFolder);
  const interactionTab = view === "likes" || view === "topics" || view === "collections" ? view : null;

  return (
    <div className="flex min-h-[calc(100dvh-3.5rem)] flex-col items-stretch lg:flex-row lg:h-[100dvh] lg:min-h-0 lg:overflow-hidden">
      <LibraryPanel allActive={allActive} onAllClick={() => setView("all")} historyActive={view === "history"}
        interactionTab={interactionTab} selectedFolderId={selectedFolder?.id ?? null} onFolderClick={setView}
        onHistoryClick={() => setView("history")} onInteractionsClick={setView} />
      {view === "history" ? <ReadingHistory key={identityKey} />
        : view === "likes" || view === "topics"
        ? <SavedInteractions key={`${identityKey}:${view}`} userId={isPending ? null : session?.user?.id ?? null} tab={view} onTabChange={setView} />
        : <LibraryTable key={`${identityKey}:${view}`} title={view === "collections" ? "已收藏" : selectedFolder?.name ?? "全部文献"}
            folderId={selectedFolder && !selectedFolder.is_default ? selectedFolder.id : undefined}
            readingStatus={selectedFolder?.system_key ?? undefined} platformOnly={view === "collections"} />}
    </div>
  );
}
