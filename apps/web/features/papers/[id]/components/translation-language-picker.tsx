"use client";

const LANGUAGES = ["中文（简体）", "English"] as const;

export function TranslationLanguagePicker({
  value,
  onSelect,
}: {
  value: string;
  onSelect: (language: string) => void;
}) {
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-2">
      <div role="group" aria-label="翻译目标语言" className="inline-flex max-w-full flex-wrap gap-1 rounded-full bg-chip p-1">
        {LANGUAGES.map((language) => {
          const selected = value === language;
          return <button key={language} type="button" aria-pressed={selected} onClick={() => onSelect(language)} className={`min-h-8 rounded-full px-3 text-xs font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${selected ? "bg-primary text-primary-foreground shadow-sm" : "text-muted hover:bg-card hover:text-ink"}`}>{language}</button>;
        })}
      </div>
    </div>
  );
}
