"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { streamAgentRun } from "@/clients/backend/agent";
import type { PaperSelectionContext } from "./paper-agent";
import { buildPaperTranslationPrompt, paperTranslationCacheKey, paperTranslationRunRequest, type PaperTranslationResult, type TranslationStatus } from "./paper-translation";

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
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    cacheRef.current.clear();
    return () => abortRef.current?.abort();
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

  const translate = useCallback(async (input: TranslationInput) => {
    const sourceText = input.sourceText.trim();
    const language = input.targetLanguage.trim().slice(0, 80);
    if (!sourceText || !language) return;
    const key = JSON.stringify([paperId, paperTranslationCacheKey(sourceText, language, input.selection)]);
    abortRef.current?.abort();
    abortRef.current = null;
    const cached = cacheRef.current.get(key);
    if (cached) {
      setActiveRequest({ paperId, key });
      setResultEntry({ paperId, result: cached });
      setStatus("completed");
      setErrorEntry(null);
      return;
    }

    const controller = new AbortController();
    abortRef.current = controller;
    setActiveRequest({ paperId, key });
    setResultEntry(null);
    setErrorEntry(null);
    setStatus("loading");
    let streamed = "";
    try {
      await streamAgentRun(paperTranslationRunRequest(sourceText, language, input.selection), {
        onDelta: (delta) => { if (abortRef.current !== controller || controller.signal.aborted) return; streamed += delta; setStatus("streaming"); setResultEntry({ paperId, result: { sourceText, translatedText: streamed, targetLanguage: language, selection: input.selection, source: input.source } }); },
        onMeta: () => {},
        onToolCall: () => {},
        onToolEnd: () => {},
        onResult: (response) => {
          if (abortRef.current !== controller || controller.signal.aborted) return;
          const translatedText = response.final_text?.trim() || (response.status === "done" ? streamed.trim() : "");
          if (response.status !== "done" || !translatedText) {
            setResultEntry(null);
            setStatus("error");
            setErrorEntry({
              paperId,
              key,
              error: response.status === "timeout"
                ? "翻译超时，请重试"
                : response.status === "stopped"
                  ? "翻译已停止，请重试"
                  : response.status === "awaiting_input"
                    ? "Agent 需要额外输入，暂未生成完整译文"
                    : response.status === "failed"
                      ? "Agent 翻译失败，请重试"
                      : "Agent 没有返回完整译文，请重试",
            });
            return;
          }
          const next = { sourceText, translatedText, targetLanguage: language, selection: input.selection, source: input.source } satisfies PaperTranslationResult;
          cacheRef.current.set(key, next);
          setResultEntry({ paperId, result: next });
          setStatus("completed");
          setErrorEntry(null);
        },
      }, controller.signal);
    } catch (reason) {
      if (controller.signal.aborted) return;
      setStatus("error");
      setErrorEntry({ paperId, key, error: reason instanceof Error ? reason.message : "翻译失败，请重试" });
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
    }
  }, [paperId]);

  const cancel = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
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

export { buildPaperTranslationPrompt };
