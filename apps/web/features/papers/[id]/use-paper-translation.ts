"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { PaperSelectionContext } from "./paper-agent";
import { paperTranslationCacheKey, type PaperTranslationResult, type TranslationStatus } from "./paper-translation";

type TranslationInput = { sourceText: string; targetLanguage: string; source: "selection" | "abstract"; selection?: PaperSelectionContext };
const LANGUAGE_KEY = "paper-reading-target-language";
const LANGUAGE_EVENT = "paper-reading-target-language-change";
const DEFAULT_LANGUAGE = "中文（简体）";

function subscribeLanguageChange(callback: () => void) {
  window.addEventListener("storage", callback);
  window.addEventListener(LANGUAGE_EVENT, callback);
  return () => { window.removeEventListener("storage", callback); window.removeEventListener(LANGUAGE_EVENT, callback); };
}
function readStoredLanguage() { return localStorage.getItem(LANGUAGE_KEY)?.trim() || DEFAULT_LANGUAGE; }
function serverLanguage() { return DEFAULT_LANGUAGE; }

export function usePaperTranslation(paperId: string) {
  const targetLanguage = useSyncExternalStore(subscribeLanguageChange, readStoredLanguage, serverLanguage);
  const [status, setStatus] = useState<TranslationStatus>("idle");
  const [activeRequest, setActiveRequest] = useState<{ paperId: string; key: string } | null>(null);
  const [resultEntry, setResultEntry] = useState<{ paperId: string; result: PaperTranslationResult } | null>(null);
  const [errorEntry, setErrorEntry] = useState<{ paperId: string; key: string; error: string } | null>(null);
  const cacheRef = useRef(new Map<string, PaperTranslationResult>());
  useEffect(() => {
    cacheRef.current.clear();
  }, [paperId]);

  const setTargetLanguage = useCallback((language: string) => {
    const next = language.trim().slice(0, 80);
    if (next) localStorage.setItem(LANGUAGE_KEY, next);
    else localStorage.removeItem(LANGUAGE_KEY);
    window.dispatchEvent(new Event(LANGUAGE_EVENT));
  }, []);

  const getCached = useCallback((sourceText: string, language = targetLanguage, selection?: PaperSelectionContext) => {
    return cacheRef.current.get(JSON.stringify([paperId, paperTranslationCacheKey(sourceText, language, selection)])) ?? null;
  }, [paperId, targetLanguage]);

  const translate = useCallback((input: TranslationInput) => {
    const sourceText = input.sourceText.trim();
    const language = input.targetLanguage.trim().slice(0, 80);
    if (!sourceText || !language) return;
    const key = JSON.stringify([paperId, paperTranslationCacheKey(sourceText, language, input.selection)]);
    const cached = cacheRef.current.get(key);
    if (cached) {
      setActiveRequest({ paperId, key });
      setResultEntry({ paperId, result: cached });
      setStatus("completed");
      setErrorEntry(null);
      return;
    }

    setActiveRequest({ paperId, key });
    setResultEntry(null);
    setStatus("error");
    setErrorEntry({ paperId, key, error: "翻译服务暂未配置，请稍后重试。" });
  }, [paperId]);

  const cancel = useCallback(() => {
    setResultEntry(null);
    setActiveRequest(null);
    setStatus((current) => current === "loading" || current === "streaming" ? "idle" : current);
  }, []);

  return {
    targetLanguage, setTargetLanguage,
    status: activeRequest?.paperId === paperId ? status : "idle" as const,
    activeKey: activeRequest?.paperId === paperId ? activeRequest.key : null,
    result: resultEntry?.paperId === paperId ? resultEntry.result : null,
    error: activeRequest?.paperId === paperId && errorEntry?.paperId === paperId && errorEntry.key === activeRequest.key ? errorEntry.error : null,
    translate, cancel, getCached,
  };
}