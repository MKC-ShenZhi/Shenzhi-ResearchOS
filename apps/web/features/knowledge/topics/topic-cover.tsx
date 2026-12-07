"use client";

import Image from "next/image";
import { useState } from "react";

export function TopicCover({ topicId, name, fallback, eager = false, className = "" }: {
  topicId: string;
  name: string;
  fallback?: string | null;
  eager?: boolean;
  className?: string;
}) {
  const [attempt, setAttempt] = useState(0);
  // Match the filename-safe suffix used by the cover generator.
  const openAlexId = /^openalex:topic:(T[0-9]+)$/.exec(topicId)?.[1];
  const mapId = Array.from(new TextEncoder().encode(topicId), byte => byte.toString(16).padStart(2, "0")).join("");
  const filename = openAlexId ?? (topicId.includes(":") && mapId.length <= 240 ? "map-" + mapId : null);
  const sources = [filename && `/topic-covers/${filename}.webp`, fallback].filter(Boolean);
  const src = sources[attempt];
  return src ? (
    <Image
      src={src}
      alt={`${name}主题封面`}
      fill
      loading={eager ? "eager" : "lazy"}
      unoptimized
      className={`object-cover ${className}`}
      onError={() => setAttempt(attempt + 1)}
    />
  ) : (
    <div role="img" aria-label={`${name}默认封面`} className="absolute inset-0 bg-gradient-to-br from-primary/20 via-primary/5 to-brand-cyan/20" />
  );
}
