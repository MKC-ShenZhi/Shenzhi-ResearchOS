"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { streamAgentRun } from "@/clients/backend/agent";
import { synthesizePaperAudioGuide } from "@/clients/backend/paper-audio-guide";
import { isAbortError } from "@/clients/backend/http";
import type { KnowledgePaperDetail } from "@/clients/knowledge";
import { buildPaperAudioGuideRequest, createPaperReadTracker, normalizePaperAudioGuideScript, type AudioGuideStatus } from "./paper-audio-guide";

export function usePaperAudioGuide(paper: Pick<KnowledgePaperDetail, "id" | "title" | "abstract">, userId: string | null) {
  const scopeKey = `${paper.id}\u0000${userId ?? ""}`;
  const [script, setScript] = useState("");
  const [status, setStatus] = useState<AudioGuideStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [playbackRate, setPlaybackRate] = useState(1);
  const [stateScope, setStateScope] = useState(scopeKey);
  if (stateScope !== scopeKey) {
    setStateScope(scopeKey);
    setScript(""); setStatus("idle"); setError(null); setAudioUrl(null);
    setCurrentTime(0); setDuration(0); setPlaybackRate(1);
  }
  const controllerRef = useRef<AbortController | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const urlRef = useRef<string | null>(null);
  const generationRef = useRef(0);

  const releaseAudio = useCallback(() => {
    audioRef.current?.pause();
    if (audioRef.current) { audioRef.current.ontimeupdate = null; audioRef.current.onloadedmetadata = null; audioRef.current.onended = null; audioRef.current.onerror = null; }
    audioRef.current = null; setCurrentTime(0); setDuration(0);
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    urlRef.current = null; setAudioUrl(null);
  }, []);
  useEffect(() => {
    controllerRef.current?.abort(); controllerRef.current = null; generationRef.current += 1;
    return () => {
      controllerRef.current?.abort();
      audioRef.current?.pause();
      if (audioRef.current) { audioRef.current.ontimeupdate = null; audioRef.current.onloadedmetadata = null; audioRef.current.onended = null; audioRef.current.onerror = null; }
      audioRef.current = null;
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
      urlRef.current = null;
    };
  }, [paper.id, userId]);

  const generateScript = useCallback(async () => {
    controllerRef.current?.abort();
    const controller = new AbortController(); const generation = ++generationRef.current;
    controllerRef.current = controller; setScript(""); setError(null); setStatus("generating_script"); releaseAudio();
    let streamed = ""; let receivedResult = false;
    let terminalError: string | null = null;
    const readTracker = createPaperReadTracker(paper.id);
    try {
      await streamAgentRun(buildPaperAudioGuideRequest(paper), {
        onDelta: (delta) => { if (!controller.signal.aborted && generationRef.current === generation) streamed += delta; },
        onMeta: () => {},
        onToolCall: (activity) => readTracker.onToolCall(activity),
        onToolEnd: (toolCallId, isError, _durationMs, _summary, cancelled) => readTracker.onToolEnd(toolCallId, isError, cancelled),
        onResult: (result) => {
          if (controller.signal.aborted || generationRef.current !== generation) return;
          if (result.status !== "done") { terminalError = result.status === "timeout" ? "导读稿生成超时，请重试" : result.status === "stopped" ? "导读稿生成已停止" : result.status === "awaiting_input" ? "Agent 需要额外输入，暂未生成完整导读稿" : "Agent 导读稿生成失败，请重试"; return; }
          if (!readTracker.hasSuccessfulRead()) { terminalError = "Agent 未能成功读取当前论文正文，请重试"; return; }
          const completed = normalizePaperAudioGuideScript(result.final_text || streamed);
          if (!completed) { terminalError = "Agent 没有生成导读稿"; return; }
          receivedResult = true; setScript(completed); setStatus("ready");
        },
      }, controller.signal);
      if (terminalError) throw new Error(terminalError);
      if (!receivedResult && !controller.signal.aborted) throw new Error("Agent 未返回完整导读稿");
    } catch (reason) {
      if (!isAbortError(reason) && generationRef.current === generation) { setError(reason instanceof Error ? reason.message : "导读稿生成失败，请重试"); setStatus("error"); }
    } finally { if (controllerRef.current === controller) controllerRef.current = null; }
  }, [paper, releaseAudio]);

  const synthesize = useCallback(async () => {
    if (!userId) { setError("登录后可生成音频"); setStatus("error"); return; }
    if (!script.trim()) return;
    controllerRef.current?.abort();
    const controller = new AbortController(); const generation = ++generationRef.current;
    controllerRef.current = controller; setError(null); setStatus("synthesizing"); releaseAudio();
    try {
      const blob = await synthesizePaperAudioGuide(userId, paper.id, script.trim(), controller.signal);
      if (generationRef.current !== generation || controller.signal.aborted) return;
      const url = URL.createObjectURL(blob); urlRef.current = url; setAudioUrl(url); setStatus("ready");
    } catch (reason) {
      if (!isAbortError(reason) && generationRef.current === generation) { setError(reason instanceof Error ? reason.message : "音频生成失败，请重试"); setStatus("error"); }
    } finally { if (controllerRef.current === controller) controllerRef.current = null; }
  }, [paper.id, releaseAudio, script, userId]);

  const play = useCallback(async (rate?: number) => {
    if (!audioUrl) return;
    let audio = audioRef.current;
    if (!audio || audio.src !== audioUrl) { audio = new Audio(audioUrl); audioRef.current = audio; }
    const actualRate = rate === undefined ? playbackRate : Number.isFinite(rate) ? Math.min(2, Math.max(0.5, rate)) : playbackRate;
    audio.playbackRate = actualRate; setPlaybackRate(actualRate);
    audio.ontimeupdate = () => setCurrentTime(audio!.currentTime);
    audio.onloadedmetadata = () => setDuration(Number.isFinite(audio!.duration) ? audio!.duration : 0);
    audio.onended = () => { setStatus("ready"); setCurrentTime(0); };
    audio.onerror = () => { setError("音频播放失败"); setStatus("error"); };
    try { await audio.play(); setStatus("playing"); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "浏览器无法播放音频"); setStatus("error"); }
  }, [audioUrl, playbackRate]);
  const pause = useCallback(() => { audioRef.current?.pause(); setStatus("paused"); }, []);
  const seek = useCallback((time: number) => {
    if (!audioRef.current || !Number.isFinite(time)) return;
    const end = Number.isFinite(audioRef.current.duration) ? audioRef.current.duration : 0;
    audioRef.current.currentTime = Math.min(end, Math.max(0, time)); setCurrentTime(audioRef.current.currentTime);
  }, []);
  const setRate = useCallback((rate: number) => {
    const next = Math.min(2, Math.max(0.5, rate)); setPlaybackRate(next);
    if (audioRef.current) audioRef.current.playbackRate = next;
  }, []);
  const cancel = useCallback(() => { controllerRef.current?.abort(); controllerRef.current = null; generationRef.current += 1; setStatus(script ? "ready" : "idle"); }, [script]);
  return { script, status, error, audioUrl, audioRef, currentTime, duration, playbackRate, generateScript, synthesize, play, pause, seek, setRate, cancel, releaseAudio };
}
