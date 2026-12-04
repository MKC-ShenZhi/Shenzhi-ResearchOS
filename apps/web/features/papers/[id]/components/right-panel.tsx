"use client";

import { useId } from "react";
import { Layers, PanelRightClose, type LucideIcon } from "lucide-react";
import type { KnowledgePaperDetail } from "@/clients/knowledge";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PaperAssistantPanel, type PaperTranslationControls } from "./paper-assistant-panel";
import { PaperTranslationView } from "./paper-translation-view";
import { PaperInfoPanel } from "./paper-info-panel";
import { PaperNotesPanel } from "../annotations/paper-notes-panel";
import type { AnnotationItem } from "@/clients/backend/paper-annotations";
import type { PaperSelectionContext } from "../paper-agent";
import type { PaperTranslationResult, TranslationMode } from "../paper-translation";
import { useAuth } from "@/components/auth/auth-provider";
import { usePaperAudioGuide } from "../use-paper-audio-guide";
import { PaperAudioGuidePanel } from "./paper-audio-guide-panel";

const PANEL_TAB_CLASS =
  "relative min-w-0 flex-1 rounded-none px-1 py-0 after:absolute after:inset-x-2 after:-bottom-px after:h-0.5 after:rounded-full after:bg-primary after:opacity-0 after:transition-opacity data-[state=active]:after:opacity-100";

function PanelEmptyState({ icon: Icon, title, description }: { icon: LucideIcon; title: string; description: string }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
      <span className="flex size-12 items-center justify-center rounded-2xl bg-primary-soft text-primary">
        <Icon className="size-5" />
      </span>
      <div>
        <p className="text-sm font-medium text-ink">{title}</p>
        <p className="mt-1 text-xs leading-5 text-muted">{description}</p>
      </div>
    </div>
  );
}

export function PaperRightPanel({
  paper,
  onCollapse,
  onMobileClose,
  tab,
  onTabChange,
  focusCitationToken,
  focusAudioToken,
  translationMode,
  onTranslationModeChange,
  onLocate,
  selectionForQuestion,
  onRemoveQuestionSelection,
  translation,
  expandedTranslation,
  onCloseTranslation,
}: {
  paper: KnowledgePaperDetail;
  onCollapse: () => void;
  onMobileClose: () => void;
  tab: string;
  onTabChange: (tab: string) => void;
  focusCitationToken: number;
  focusAudioToken: number;
  translationMode: TranslationMode;
  onTranslationModeChange: (mode: TranslationMode) => void;
  onLocate: (item: AnnotationItem) => void;
  selectionForQuestion: PaperSelectionContext | null;
  onRemoveQuestionSelection: () => void;
  translation: PaperTranslationControls;
  expandedTranslation: PaperTranslationResult | null;
  onCloseTranslation: () => void;
}) {
  const id = useId();
  const { session } = useAuth();
  const userId = session?.user?.id ?? null;
  const audioGuide = usePaperAudioGuide(paper, userId);
  const tabIds = {
    info: `${id}-tab-info`,
    assistant: `${id}-tab-assistant`,
    notes: `${id}-tab-notes`,
    similar: `${id}-tab-similar`,
  };
  const panelIds = {
    info: `${id}-panel-info`,
    assistant: `${id}-panel-assistant`,
    notes: `${id}-panel-notes`,
    similar: `${id}-panel-similar`,
  };
  return (
    <aside className="paper-assistant-panel flex min-h-0 w-full min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-line bg-card lg:h-full">
      <Tabs value={tab} onValueChange={onTabChange} className="flex h-full min-h-0 flex-col">
        <div className="flex h-12 w-full shrink-0 items-stretch gap-1 border-b border-line px-3">
          <TabsList aria-label="论文工具" className="paper-tool-tabs flex min-w-0 flex-1 items-stretch gap-0.5">
            <TabsTrigger id={tabIds.info} aria-controls={panelIds.info} value="info" className={PANEL_TAB_CLASS}>论文信息</TabsTrigger>
            <TabsTrigger id={tabIds.assistant} aria-controls={panelIds.assistant} value="assistant" className={PANEL_TAB_CLASS}>助手</TabsTrigger>
            <TabsTrigger id={tabIds.notes} aria-controls={panelIds.notes} value="notes" className={PANEL_TAB_CLASS}>笔记</TabsTrigger>
            <TabsTrigger id={tabIds.similar} aria-controls={panelIds.similar} value="similar" className={PANEL_TAB_CLASS}>相关</TabsTrigger>
          </TabsList>
          <button
            type="button"
            aria-label="收起 Assistant"
            title="收起 Assistant"
            className="hidden size-9 shrink-0 self-center items-center justify-center rounded-lg text-muted transition-colors hover:bg-primary-soft hover:text-primary lg:inline-flex"
            onClick={onCollapse}
          >
            <PanelRightClose className="size-[18px]" />
          </button>
          <button type="button" aria-label="返回论文阅读" onClick={onMobileClose} className="inline-flex size-9 shrink-0 self-center items-center justify-center rounded-lg text-muted hover:bg-primary-soft lg:hidden"><PanelRightClose className="size-[18px]" /></button>
        </div>
        <div id={panelIds.info} role="tabpanel" aria-labelledby={tabIds.info} hidden={tab !== "info"} className={tab === "info" ? "min-h-0 flex-1 overflow-y-auto" : "hidden"}>
          <PaperInfoPanel paper={paper} focusCitationToken={focusCitationToken} focusAudioToken={focusAudioToken} audioGuide={<PaperAudioGuidePanel guide={audioGuide} authenticated={Boolean(userId)} />} translationMode={translationMode} onTranslationModeChange={onTranslationModeChange} />
        </div>
        {/* Keep the assistant mounted while switching tabs to preserve its session/stream. */}
        <div id={panelIds.assistant} role="tabpanel" aria-labelledby={tabIds.assistant} hidden={tab !== "assistant"} className={tab === "assistant" ? "flex min-h-0 flex-1 flex-col" : "hidden"}>
          <div className={expandedTranslation ? "hidden" : "flex min-h-0 flex-1 flex-col"}><PaperAssistantPanel paper={paper} selectionForQuestion={selectionForQuestion} onRemoveQuestionSelection={onRemoveQuestionSelection} translation={translation} /></div>
          {expandedTranslation && <PaperTranslationView translation={expandedTranslation} onClose={onCloseTranslation} />}
        </div>
        <div id={panelIds.notes} role="tabpanel" aria-labelledby={tabIds.notes} hidden={tab !== "notes"} className={tab === "notes" ? "min-h-0 flex-1 overflow-y-auto" : "hidden"}>
          <PaperNotesPanel onLocate={onLocate} />
        </div>
        <div id={panelIds.similar} role="tabpanel" aria-labelledby={tabIds.similar} hidden={tab !== "similar"} className={tab === "similar" ? "min-h-0 flex-1 overflow-y-auto" : "hidden"}>
          <PanelEmptyState icon={Layers} title="相关内容即将上线" description="相似论文能力正在接入。" />
        </div>
      </Tabs>
    </aside>
  );
}
