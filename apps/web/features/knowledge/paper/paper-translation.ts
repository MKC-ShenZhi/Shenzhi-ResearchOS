import type { AnnotationColor, AnnotationCreate } from "@/clients/backend/paper-annotations";
import type { PaperSelectionContext } from "./paper-agent";

export type TranslationMode = "original" | "translated" | "bilingual";
export type TranslationStatus = "idle" | "loading" | "streaming" | "completed" | "error";
export interface PaperTranslationResult {
  sourceText: string;
  translatedText: string;
  targetLanguage: string;
  selection?: PaperSelectionContext;
  source: "selection" | "abstract";
}

export function normalizePdfSelectionText(text: string): string {
  const paragraphMarker = "\u0000PDF_PARAGRAPH\u0000";
  return text
    .replace(/(?<=[\p{L}])[-\u2010\u00ad][\t ]*\r?\n[\t ]*(?=[\p{Ll}])/gu, "")
    .replace(/[\t ]*\r?\n[\t ]*\r?\n(?:[\t ]*\r?\n)*/g, paragraphMarker)
    .replace(/[\t ]*\r?\n[\t ]*/g, " ")
    .replace(/[\t ]{2,}/g, " ")
    .replaceAll(paragraphMarker, "\n\n")
    .trim();
}

export function paperTranslationCacheKey(
  sourceText: string,
  targetLanguage: string,
  selection?: PaperSelectionContext,
): string {
  const sourceIdentity = selection
    ? [selection.paperId, selection.pageNumber, selection.documentFingerprint, selection.anchor, selection.selectedText]
    : null;
  return JSON.stringify([sourceText, targetLanguage.trim().toLocaleLowerCase(), sourceIdentity]);
}

export function paperTranslationMatchesSelection(
  result: PaperTranslationResult | null | undefined,
  selection: PaperSelectionContext,
  targetLanguage: string,
): result is PaperTranslationResult {
  return result?.source === "selection"
    && result.targetLanguage.trim().toLocaleLowerCase() === targetLanguage.trim().toLocaleLowerCase()
    && result.sourceText === selection.selectedText
    && paperTranslationCacheKey(result.sourceText, result.targetLanguage, result.selection)
      === paperTranslationCacheKey(selection.selectedText, targetLanguage, selection);
}

export function translationAnnotationInput(
  selection: PaperSelectionContext,
  translatedText: string,
  color: AnnotationColor = "yellow",
): AnnotationCreate {
  return {
    page_number: selection.pageNumber,
    kind: "note",
    selected_text: selection.selectedText,
    note_content: translatedText,
    color,
    document_fingerprint: selection.documentFingerprint,
    anchor: selection.anchor,
  };
}
