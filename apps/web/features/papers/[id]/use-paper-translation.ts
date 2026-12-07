"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { translatePaperText } from "@/clients/backend/paper-translation";
import { isAbortError } from "@/clients/backend/http";
import type { PaperSelectionContext } from "./paper-agent";
import { normalizePdfSelectionText, paperTranslationCacheKey, type PaperTranslationResult, type TranslationStatus } from "./paper-translation";

type TranslationInput = { sourceText: string; targetLanguage: string; source: "selection" | "abstract"; selection?: PaperSelectionContext };
type RequestState = { userId: string | null; paperId: string; key: string };
const LANGUAGE_KEY = "paper-reading-target-language";
const LANGUAGE_EVENT = "paper-reading-target-language-change";
const DEFAULT_LANGUAGE = "中文（简体）";
const MAX_CACHE_ENTRIES = 50;

function subscribeLanguageChange(callback: () => void) {
  window.addEventListener("storage", callback);
  window.addEventListener(LANGUAGE_EVENT, callback);
  return () => { window.removeEventListener("storage", callback); window.removeEventListener(LANGUAGE_EVENT, callback); };
}
function readStoredLanguage() { return localStorage.getItem(LANGUAGE_KEY)?.trim() || DEFAULT_LANGUAGE; }
function serverLanguage() { return DEFAULT_LANGUAGE; }

export function usePaperTranslation(paperId: string, userId: string | null) {
  const targetLanguage = useSyncExternalStore(subscribeLanguageChange, readStoredLanguage, serverLanguage);
  const scope = JSON.stringify([paperId, userId]);
  const [stateScope, setStateScope] = useState(scope);
  const [status, setStatus] = useState<TranslationStatus>("idle");
  const [activeRequest, setActiveRequest] = useState<RequestState | null>(null);
  const [resultEntry, setResultEntry] = useState<{ userId: string | null; paperId: string; result: PaperTranslationResult } | null>(null);
  const [errorEntry, setErrorEntry] = useState<RequestState & { error: string } | null>(null);
  const cacheRef = useRef(new Map<string, PaperTranslationResult>());
  const controllerRef = useRef<AbortController | null>(null);
  const inFlightRef = useRef<{ key: string; controller: AbortController } | null>(null);
  const requestIdRef = useRef(0);

  if (stateScope !== scope) {
    setStateScope(scope);
    setActiveRequest(null);
    setResultEntry(null);
    setErrorEntry(null);
    setStatus("idle");
  }

  useEffect(() => {
    controllerRef.current?.abort();
    inFlightRef.current = null;
    cacheRef.current.clear();
    return () => {
      controllerRef.current?.abort();
      inFlightRef.current = null;
      requestIdRef.current += 1;
    };
  }, [paperId, userId]);

  const setTargetLanguage = useCallback((language: string) => {
    const next = language.trim().slice(0, 80);
    if (next) localStorage.setItem(LANGUAGE_KEY, next);
    else localStorage.removeItem(LANGUAGE_KEY);
    window.dispatchEvent(new Event(LANGUAGE_EVENT));
  }, []);

  const scopedCacheKey = useCallback((sourceText: string, language: string, selection?: PaperSelectionContext) => (
    JSON.stringify([userId, paperId, paperTranslationCacheKey(sourceText, language, selection)])
  ), [paperId, userId]);

  const getCached = useCallback((sourceText: string, language = targetLanguage, selection?: PaperSelectionContext) => {
    if (!userId) return null;
    return cacheRef.current.get(scopedCacheKey(sourceText, language, selection)) ?? null;
  }, [scopedCacheKey, targetLanguage, userId]);

  const translate = useCallback(async (input: TranslationInput) => {
    const originalText = input.sourceText;
    const requestText = (input.source === "selection" ? normalizePdfSelectionText(originalText) : originalText).trim();
    const language = input.targetLanguage.trim().slice(0, 80);
    if (!requestText || !language) return;
    const key = JSON.stringify([paperId, paperTranslationCacheKey(originalText, language, input.selection)]);
    const request = { userId, paperId, key };
    const cacheKey = scopedCacheKey(originalText, language, input.selection);
    if (inFlightRef.current?.key === cacheKey && !inFlightRef.current.controller.signal.aborted) return;
    const cached = userId ? cacheRef.current.get(cacheKey) : null;
    if (cached) {
      controllerRef.current?.abort();
      inFlightRef.current = null;
      requestIdRef.current += 1;
      setActiveRequest(request);
      setResultEntry({ userId, paperId, result: cached });
      setStatus("completed");
      setErrorEntry(null);
      return;
    }

    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    inFlightRef.current = { key: cacheKey, controller };
    const requestId = ++requestIdRef.current;
    setActiveRequest(request);
    setResultEntry(null);
    setErrorEntry(null);
    if (!userId) {
      inFlightRef.current = null;
      controllerRef.current = null;
      setStatus("error");
      setErrorEntry({ ...request, error: "登录后即可使用论文翻译。" });
      return;
    }
    setStatus("loading");

    try {
      const response = await translatePaperText(paperId, userId, {
        sourceText: requestText,
        targetLanguage: language,
        source: input.source,
      }, controller.signal);
      if (controller.signal.aborted || requestId !== requestIdRef.current) return;
      const result: PaperTranslationResult = {
        sourceText: originalText,
        translatedText: response.translated_text,
        targetLanguage: language,
        selection: input.selection,
        source: input.source,
      };
      cacheRef.current.set(cacheKey, result);
      if (cacheRef.current.size > MAX_CACHE_ENTRIES) {
        const oldestKey = cacheRef.current.keys().next().value;
        if (oldestKey) cacheRef.current.delete(oldestKey);
      }
      setResultEntry({ userId, paperId, result });
      setStatus("completed");
    } catch (error) {
      if (controller.signal.aborted || requestId !== requestIdRef.current || isAbortError(error)) return;
      setStatus("error");
      setErrorEntry({ ...request, error: error instanceof Error ? error.message : "翻译失败，请稍后重试。" });
    } finally {
      if (inFlightRef.current?.controller === controller) inFlightRef.current = null;
    }
  }, [paperId, scopedCacheKey, userId]);

  const cancel = useCallback(() => {
    controllerRef.current?.abort();
    inFlightRef.current = null;
    requestIdRef.current += 1;
    setResultEntry(null);
    setActiveRequest(null);
    setErrorEntry(null);
    setStatus((current) => current === "loading" || current === "streaming" ? "idle" : current);
  }, []);

  const activeMatches = activeRequest?.paperId === paperId && activeRequest.userId === userId;
  return {
    targetLanguage, setTargetLanguage,
    status: activeMatches ? status : "idle" as const,
    activeKey: activeMatches ? activeRequest.key : null,
    result: resultEntry?.paperId === paperId && resultEntry.userId === userId ? resultEntry.result : null,
    error: activeMatches && errorEntry?.paperId === paperId && errorEntry.userId === userId && errorEntry.key === activeRequest.key ? errorEntry.error : null,
    translate, cancel, getCached,
  };
}
