import { File as FileIcon, FileArchive, FileSpreadsheet, FileText } from "lucide-react";
import type { FileBlock as FileBlockData } from "../../../../clients/backend/agent-message";
import { filePresentation } from "./file-presentation";

const ICONS = { document: FileText, spreadsheet: FileSpreadsheet, archive: FileArchive, file: FileIcon };

export function FileBlock({ block }: { block: FileBlockData }) {
  const presentation = filePresentation(block.mime_type);
  const Icon = ICONS[presentation.icon];
  return <a href={block.url} target="_blank" rel="noopener noreferrer" aria-label={`打开或下载文件：${block.filename}`}
    className="flex w-full max-w-md items-center gap-3 rounded-lg border border-line bg-card p-3 no-underline transition-colors hover:bg-chip focus-visible:outline-2 focus-visible:outline-primary">
    <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
      <Icon aria-hidden className="size-5" />
    </span>
    <span className="min-w-0">
      <span className="block truncate text-sm font-medium text-ink" title={block.filename}>{block.filename}</span>
      <span className="mt-0.5 block text-xs text-muted">{presentation.label}</span>
    </span>
  </a>;
}
