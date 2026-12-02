"use client";

import { useState } from "react";
import { Share2 } from "lucide-react";
import type { KnowledgePaperDetail } from "@/clients/knowledge";
import { paperHref } from "@/lib/navigation/paper";

export function PaperShareButton({ paper }: { paper: Pick<KnowledgePaperDetail, "id" | "title"> }) {
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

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
      {message && <span role="status" className="sr-only">{message}</span>}
      {error && <span role="alert" className="sr-only">{error}</span>}
    </>
  );
}
