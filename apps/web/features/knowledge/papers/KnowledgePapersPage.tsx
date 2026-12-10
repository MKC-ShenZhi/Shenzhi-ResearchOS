"use client";

import { useState } from "react";
import { useAuth } from "@/components/auth/auth-provider";
import { LibraryPanel } from "@/features/knowledge/papers/components/library-panel";
import { LibraryTable } from "@/features/knowledge/papers/components/library-table";
import { ReadingHistory } from "@/features/knowledge/papers/components/reading-history";
import { SavedInteractions, type SavedInteractionsTab } from "@/features/knowledge/papers/components/saved-interactions";
import { useCollections } from "@/stores/collections";

/** 我的文献 `/knowledge/papers` —— 保留收藏、文件夹与阅读历史能力。 */
export function KnowledgePapersPage() {
  const { session, isPending } = useAuth();
  const identityKey = isPending ? "pending" : session?.user?.id ?? "anonymous";
  const [historyActive, setHistoryActive] = useState(false);
  const [interactionTab, setInteractionTab] = useState<SavedInteractionsTab | null>(null);
  const [requestedFolderId, setRequestedFolderId] = useState<number | null>(null);
  const collectionState = useCollections();
  const folders = !isPending && collectionState.identityKey === (session?.user?.id ?? null)
    ? collectionState.folders : [];
  const selectedFolderId = folders.some((folder) => folder.id === requestedFolderId)
    ? requestedFolderId : folders[0]?.id ?? null;

  function selectFolder(folderId: number) {
    setRequestedFolderId(folderId);
    setHistoryActive(false);
    setInteractionTab(null);
  }

  return (
    <div className="flex min-h-[calc(100dvh-3.5rem)] flex-col items-stretch lg:flex-row lg:h-[100dvh] lg:min-h-0 lg:overflow-hidden">
      <LibraryPanel historyActive={historyActive} interactionTab={interactionTab} selectedFolderId={selectedFolderId} onFolderClick={selectFolder} onHistoryClick={() => { setHistoryActive(true); setInteractionTab(null); }} onInteractionsClick={(tab) => { setInteractionTab(tab); setHistoryActive(false); }} />
      {interactionTab
        ? <SavedInteractions key={`${identityKey}:${interactionTab}`} userId={isPending ? null : session?.user?.id ?? null} tab={interactionTab} onTabChange={setInteractionTab} />
        : historyActive
        ? <ReadingHistory key={identityKey} />
        : <LibraryTable key={`${identityKey}:${selectedFolderId ?? "empty"}`} folderId={selectedFolderId} />}
    </div>
  );
}
