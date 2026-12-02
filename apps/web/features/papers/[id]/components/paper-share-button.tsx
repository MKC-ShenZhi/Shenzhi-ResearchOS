"use client";

import { useEffect, useState } from "react";
import { Share2 } from "lucide-react";
import type { KnowledgePaperDetail } from "@/clients/knowledge";
import { paperHref } from "@/lib/navigation/paper";

export function PaperShareButton({ paper }: { paper: Pick<KnowledgePaperDetail, "id" | "title"> }) {
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!message && !error) return;
    const timeout = window.setTimeout(() => {
      setMessage(null);
      setError(null);
    }, 4000);
    return () => window.clearTimeout(timeout);
  }, [error, message]);

  const share = async () => {
    setMessage(null);
    setError(null);
    const url = new URL(paperHref(paper.id), window.location.origin).toString();
    try {
      if (typeof navigator.share === "function") {
        await navigator.share({ title: paper.title, url });
        setMessage("已打开分享面板");
        return;
      }
      if (!navigator.clipboard?.writeText) throw new Error("clipboard-unavailable");
      await navigator.clipboard.writeText(url);
      setMessage("论文链接已复制");
    } catch (reason) {
      if (reason instanceof Error && reason.name === "AbortError") return;
      setError("无法分享或复制论文链接，请检查浏览器权限后重试。");
    }
  };

  return (
    <>
      <button
        type="button"
        aria-label="分享论文"
        title="分享论文"
        onClick={() => void share()}
        className="inline-flex size-9 shrink-0 items-center justify-center rounded-lg text-muted transition-colors hover:bg-primary-soft hover:text-primary"
      >
        <Share2 aria-hidden="true" className="size-[18px]" />
      </button>
      {message && <span role="status" aria-live="polite" className="fixed bottom-4 right-4 z-50 max-w-[calc(100vw-2rem)] rounded-lg border border-line bg-card px-4 py-3 text-sm text-ink shadow-card">{message}</span>}
      {error && <span role="alert" aria-live="assertive" className="fixed bottom-4 right-4 z-50 max-w-[calc(100vw-2rem)] rounded-lg border border-danger/30 bg-card px-4 py-3 text-sm text-danger shadow-card">{error}</span>}
    </>
  );
}
