"use client";

import { useEffect, useState } from "react";
import { Share2 } from "lucide-react";
import type { KnowledgePaperDetail } from "@/clients/knowledge";
import { paperHref } from "@/lib/navigation/paper";

export function PaperShareButton({ paper }: { paper: Pick<KnowledgePaperDetail, "id" | "title"> }) {
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copying, setCopying] = useState(false);

  useEffect(() => {
    if (!message && !error) return;
    const timeout = window.setTimeout(() => {
      setMessage(null);
      setError(null);
    }, 4000);
    return () => window.clearTimeout(timeout);
  }, [error, message]);

  const copyShareLink = async () => {
    if (copying) return;
    setMessage(null);
    setError(null);
    const url = new URL(paperHref(paper.id), window.location.origin).toString();
    setCopying(true);
    try {
      if (!navigator.clipboard?.writeText) throw new Error("clipboard-unavailable");
      await navigator.clipboard.writeText(url);
      setMessage("论文分享链接已复制");
    } catch {
      setError("无法分享或复制论文链接，请检查浏览器权限后重试。");
    } finally {
      setCopying(false);
    }
  };

  return (
    <>
      <span className="relative inline-flex shrink-0">
        <button
          type="button"
          aria-label={copying ? "正在复制论文分享链接" : "复制论文分享链接"}
          title={copying ? "正在复制…" : "复制论文分享链接"}
          disabled={copying}
          onClick={() => void copyShareLink()}
          className="inline-flex h-12 shrink-0 items-center justify-center gap-2 rounded-full border border-line bg-card px-5 text-base font-medium text-ink-2 shadow-sm transition-colors hover:border-primary/30 hover:bg-primary-soft hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 disabled:cursor-progress disabled:opacity-60"
        >
          <Share2 aria-hidden="true" className="size-5" />
          <span>分享</span>
        </button>
        {(message || error) && (
          <span
            role={error ? "alert" : "status"}
            aria-live={error ? "assertive" : "polite"}
            className={`absolute left-1/2 top-full z-30 mt-2 w-max max-w-[min(22rem,calc(100vw-2rem))] -translate-x-1/2 rounded-lg border bg-card px-3 py-2 text-xs shadow-card ${error ? "border-danger/30 text-danger" : "border-line text-ink"}`}
          >
            {error || message}
          </span>
        )}
      </span>
    </>
  );
}
