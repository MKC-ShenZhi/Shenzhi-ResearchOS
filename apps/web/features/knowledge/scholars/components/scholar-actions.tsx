"use client";

import { useState } from "react";
import { Share2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FollowButton } from "@/features/scholars/components/follow-button";
import { scholarHref } from "@/lib/navigation/scholar";

export function ScholarActions({ scholarId }: { scholarId: string }) {
  const [shareStatus, setShareStatus] = useState<"copied" | "error" | null>(null);

  async function copyLink() {
    setShareStatus(null);
    try {
      if (!navigator.clipboard?.writeText) throw new Error("clipboard-unavailable");
      await navigator.clipboard.writeText(new URL(scholarHref(scholarId), window.location.origin).toString());
      setShareStatus("copied");
    } catch {
      setShareStatus("error");
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <FollowButton scholarId={scholarId} className="h-9 rounded-lg px-3 text-sm" />
      <Button type="button" variant="outline" size="sm" className="h-9 px-3 text-sm" onClick={() => void copyLink()}>
        <Share2 aria-hidden="true" />
        分享
      </Button>
      {shareStatus ? (
        <span role={shareStatus === "error" ? "alert" : "status"} className={`text-xs ${shareStatus === "error" ? "text-danger" : "text-muted"}`}>
          {shareStatus === "copied" ? "学者主页链接已复制" : "复制失败，请检查浏览器权限"}
        </span>
      ) : null}
    </div>
  );
}
