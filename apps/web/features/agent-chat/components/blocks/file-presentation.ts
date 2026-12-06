/** Exact MIME mappings; unknown registered types deliberately use a generic file. */
const FILE_TYPES: Record<string, { label: string; icon: "document" | "spreadsheet" | "archive" | "file" }> = {
  "application/pdf": { label: "PDF 文档", icon: "document" },
  "application/msword": { label: "Word 文档", icon: "document" },
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": { label: "Word 文档", icon: "document" },
  "application/vnd.ms-excel": { label: "Excel 表格", icon: "spreadsheet" },
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": { label: "Excel 表格", icon: "spreadsheet" },
  "text/csv": { label: "CSV 表格", icon: "spreadsheet" },
  "text/markdown": { label: "Markdown 文档", icon: "document" },
  "text/plain": { label: "文本文件", icon: "document" },
  "application/vnd.ms-powerpoint": { label: "PowerPoint 演示文稿", icon: "document" },
  "application/vnd.openxmlformats-officedocument.presentationml.presentation": { label: "PowerPoint 演示文稿", icon: "document" },
  "application/zip": { label: "ZIP 压缩包", icon: "archive" },
};

export function filePresentation(mimeType: string) {
  return FILE_TYPES[mimeType.toLowerCase()] ?? { label: "文件", icon: "file" as const };
}
