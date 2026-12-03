"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { fetchAgentConfig, streamAgentRun } from "@/clients/backend/agent";
import type { PaperSelectionContext } from "./paper-agent";
import { buildPaperTranslationPrompt, normalizePaperTranslationText, paperTranslationCacheKey, paperTranslationErrorMessage, paperTranslationRunRequest, type PaperTranslationResult, type TranslationStatus } from "./paper-translation";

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
  const inFlightRef = useRef<{ key: string; controller: AbortController } | null>(null);
  const modelRef = useRef<string | null>(null);
  const configRef = useRef<Promise<void> | null>(null);

  const ensureTranslationModel = useCallback(async () => {
    if (modelRef.current) return modelRef.current;
    if (!configRef.current) {
      configRef.current = fetchAgentConfig().then((config) => {
        modelRef.current = config.default_model?.trim() || null;
      }).finally(() => { configRef.current = null; });
    }
    await configRef.current;
    if (!modelRef.current) {
      throw new Error("当前没有可用的 AI 对话模型，请检查模型配置后重试");
    }
    return modelRef.current;
  }, []);

  useEffect(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    inFlightRef.current = null;
    cacheRef.current.clear();
    return () => { abortRef.current?.abort(); inFlightRef.current = null; };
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
    if (inFlightRef.current?.key === key && !inFlightRef.current.controller.signal.aborted) return;
    abortRef.current?.abort();
    abortRef.current = null;
    inFlightRef.current = null;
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
    inFlightRef.current = { key, controller };
    setActiveRequest({ paperId, key });
    setResultEntry(null);
    setErrorEntry(null);
    setStatus("loading");
    let streamed = "";
    try {
      const model = await ensureTranslationModel();
      if (abortRef.current !== controller || controller.signal.aborted) return;
      await streamAgentRun(paperTranslationRunRequest(sourceText, language, model, input.selection), {
        onDelta: (delta) => { if (abortRef.current !== controller || controller.signal.aborted) return; streamed += delta; setStatus("streaming"); setResultEntry({ paperId, result: { sourceText, translatedText: normalizePaperTranslationText(streamed), targetLanguage: language, selection: input.selection, source: input.source } }); },
        onMeta: () => {},
        onToolCall: () => {},
        onToolEnd: () => {},
        onResult: (response) => {
          if (abortRef.current !== controller || controller.signal.aborted) return;
          const translatedText = normalizePaperTranslationText(response.final_text?.trim() || (response.status === "done" ? streamed.trim() : ""));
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
      setErrorEntry({ paperId, key, error: paperTranslationErrorMessage(reason) });
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      if (inFlightRef.current?.controller === controller) inFlightRef.current = null;
    }
  }, [ensureTranslationModel, paperId]);

  const cancel = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    inFlightRef.current = null;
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
