"use client";

import { useState } from "react";

const LANGUAGES = [
  "中文（简体）", "繁体中文", "English", "日语", "韩语", "法语", "德语", "西班牙语",
  "意大利语", "荷兰语", "葡萄牙语", "俄语", "泰语", "阿拉伯语", "越南语",
] as const;

export function TranslationLanguagePicker({
  value,
  onSelect,
  onCustomApply = onSelect,
}: {
  value: string;
  onSelect: (language: string) => void;
  onCustomApply?: (language: string) => void;
}) {
  const [editingCustom, setEditingCustom] = useState(false);
  const [draft, setDraft] = useState("");
  const isPreset = LANGUAGES.includes(value as typeof LANGUAGES[number]);

  const beginCustom = () => {
    setDraft(isPreset ? "" : value);
    setEditingCustom(true);
  };

  return (
    <div className="flex min-w-0 flex-wrap items-center gap-2">
      <div role="group" aria-label="翻译目标语言" className="inline-flex max-w-full flex-wrap gap-1 rounded-full bg-chip p-1">
        {LANGUAGES.map((language) => {
          const selected = value === language && !editingCustom;
          return <button key={language} type="button" aria-pressed={selected} onClick={() => { setEditingCustom(false); onSelect(language); }} className={`min-h-8 rounded-full px-3 text-xs font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${selected ? "bg-primary text-primary-foreground shadow-sm" : "text-muted hover:bg-card hover:text-ink"}`}>{language}</button>;
        })}
        <button type="button" aria-pressed={!isPreset || editingCustom} onClick={beginCustom} className={`min-h-8 rounded-full px-3 text-xs font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${!isPreset || editingCustom ? "bg-primary text-primary-foreground shadow-sm" : "text-muted hover:bg-card hover:text-ink"}`}>自定义…</button>
      </div>
      {(!isPreset || editingCustom) && <div className="flex min-w-0 flex-1 items-center gap-1.5">
        <input aria-label="自定义目标语言" value={editingCustom ? draft : value} maxLength={80} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && draft.trim()) { const language = draft.trim().slice(0, 80); setEditingCustom(false); onCustomApply(language); } }} placeholder="输入语言名称，如 French" className="min-h-9 min-w-0 flex-1 rounded-lg border border-line bg-background px-2.5 text-xs outline-none focus:border-primary" />
        {editingCustom && <button type="button" disabled={!draft.trim()} onClick={() => { const language = draft.trim().slice(0, 80); setEditingCustom(false); onCustomApply(language); }} className="min-h-9 rounded-lg border border-line px-3 text-xs font-medium text-ink hover:bg-chip disabled:opacity-50">应用</button>}
      </div>}
    </div>
  );
}
