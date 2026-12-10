"use client";

import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { ChevronDown } from "lucide-react";

export type PaperSelectOption<T extends string = string> = {
  value: T;
  label: string;
};

export function PaperSelect<T extends string>({
  label,
  value,
  options,
  onChange,
  className = "w-36",
}: {
  label: string;
  value: T;
  options: readonly PaperSelectOption<T>[];
  onChange: (value: T) => void;
  className?: string;
}) {
  const id = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const selectedIndex = Math.max(0, options.findIndex((option) => option.value === value));
  const [activeIndex, setActiveIndex] = useState(selectedIndex);
  const selected = options[selectedIndex];

  useEffect(() => {
    if (!open) return;
    const closeOutside = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, [open]);

  const showMenu = () => {
    setActiveIndex(selectedIndex);
    setOpen(true);
  };

  const choose = (index: number) => {
    const option = options[index];
    if (!option) return;
    onChange(option.value);
    setOpen(false);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key === "Escape" && open) {
      event.preventDefault();
      setOpen(false);
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) {
        showMenu();
        return;
      }
      const direction = event.key === "ArrowDown" ? 1 : -1;
      setActiveIndex((index) => (index + direction + options.length) % options.length);
      return;
    }
    if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      if (!open) showMenu();
      setActiveIndex(event.key === "Home" ? 0 : options.length - 1);
      return;
    }
    if ((event.key === "Enter" || event.key === " ") && open) {
      event.preventDefault();
      choose(activeIndex);
    }
  };

  return (
    <div
      ref={rootRef}
      className={`relative inline-flex ${className}`}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOpen(false);
      }}
    >
      <button
        type="button"
        role="combobox"
        aria-label={label}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={`${id}-options`}
        aria-activedescendant={open ? `${id}-option-${activeIndex}` : undefined}
        onClick={() => open ? setOpen(false) : showMenu()}
        onKeyDown={handleKeyDown}
        className="inline-flex min-h-10 w-full items-center justify-between gap-3 rounded-full border border-line bg-card px-4 text-sm font-medium text-ink-2 shadow-sm transition-colors hover:border-primary/40 hover:bg-primary-soft/35 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
      >
        <span className="truncate">{selected?.label ?? value}</span>
        <ChevronDown aria-hidden="true" className={`size-4 shrink-0 text-muted transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <div
        id={`${id}-options`}
        role="listbox"
        aria-label={label}
        className="absolute right-0 top-full z-30 mt-1.5 min-w-full overflow-hidden rounded-xl border border-line bg-card p-1.5 shadow-lg"
      >
        {options.map((option, index) => {
          const isSelected = option.value === value;
          const isActive = index === activeIndex;
          return <button
            key={option.value}
            id={`${id}-option-${index}`}
            type="button"
            role="option"
            tabIndex={-1}
            aria-selected={isSelected}
            onMouseEnter={() => setActiveIndex(index)}
            onClick={() => choose(index)}
            className={`block min-h-9 w-full rounded-lg px-3 text-left text-sm transition-colors ${isSelected ? "bg-primary-soft font-medium text-primary" : "text-ink-2"} ${isActive && !isSelected ? "bg-chip" : ""} hover:bg-primary-soft hover:text-primary focus-visible:outline-2 focus-visible:outline-primary`}
          >
            {option.label}
          </button>;
        })}
      </div>}
    </div>
  );
}
