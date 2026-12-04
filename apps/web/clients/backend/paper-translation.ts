import { apiJson, expectedUserHeaders } from './http';

export type PaperTranslationSource = 'selection' | 'abstract';

export interface PaperTranslationInput {
  sourceText: string;
  sourceLanguage?: 'auto';
  targetLanguage: string;
  source: PaperTranslationSource;
}

export interface PaperTranslationDto {
  translated_text: string;
  source_language: string;
  target_language: string;
  provider: 'baidu' | 'youdao' | 'microsoft';
}

export async function translatePaperText(
  paperId: string,
  userId: string,
  input: PaperTranslationInput,
  signal: AbortSignal,
): Promise<PaperTranslationDto> {
  return apiJson<PaperTranslationDto>(`/papers/${encodeURIComponent(paperId)}/translation`, {
    method: 'POST',
    headers: expectedUserHeaders(userId),
    body: JSON.stringify({
      source_text: input.sourceText,
      source_language: input.sourceLanguage ?? 'auto',
      target_language: input.targetLanguage,
      source: input.source,
    }),
    signal,
    cache: 'no-store',
  }, 'v1', 100_000);
}
