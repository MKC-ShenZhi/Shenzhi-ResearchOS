import type { KnowledgePaperDetail } from "@/clients/knowledge";

type CitationPaper = Pick<KnowledgePaperDetail, "title" | "authors" | "year" | "venue" | "doi">;

function authorName(author: unknown): string {
  if (typeof author === "string") return author.trim();
  if (author && typeof author === "object" && "name" in author && typeof author.name === "string") {
    return author.name.trim();
  }
  return "";
}

function present(value: string | number | null | undefined): string | null {
  if (value === null || value === undefined) return null;
  const text = String(value).trim();
  return text || null;
}

export function formatCitationText(paper: CitationPaper): string {
  const authors = paper.authors.map(authorName).filter(Boolean);
  const year = present(paper.year);
  const title = present(paper.title) ?? "未提供标题";
  const venue = present(paper.venue);
  const doi = present(paper.doi);
  const parts = [
    authors.length ? `${authors.join(", ")}.` : null,
    year ? `(${year}).` : null,
    `${title}.`,
    venue ? `${venue}.` : null,
    doi ? `https://doi.org/${doi.replace(/^https?:\/\/(dx\.)?doi\.org\//i, "")}` : null,
  ].filter((part): part is string => part !== null);
  return parts.join(" ");
}

function escapeBibTeXValue(value: string): string {
  const escaped: Record<string, string> = {
    "\\": "\\textbackslash{}", "{": "\\{", "}": "\\}", "%": "\\%", "&": "\\&",
    "#": "\\#", "_": "\\_", "$": "\\$", "~": "\\textasciitilde{}", "^": "\\textasciicircum{}",
  };
  return Array.from(value, (character) => escaped[character] ?? character).join("");
}

export function generateCitationKey(paper: CitationPaper): string {
  const author = paper.authors.map(authorName).find(Boolean)?.split(/\s+/).at(-1)?.toLowerCase() ?? "paper";
  const year = present(paper.year) ?? "nd";
  const words = (present(paper.title) ?? "untitled").match(/[A-Za-z0-9]+/g) ?? ["untitled"];
  const title = words.map((word, index) => index === 0 ? word.toLowerCase() : word[0].toUpperCase() + word.slice(1)).join("");
  return `${author.replace(/[^a-z0-9]/g, "")}${year.replace(/[^a-z0-9]/gi, "")}${title}`;
}

export function generateCitationFilename(title: string): string {
  const safe = title
    .replace(/[<>:"/\\|?*\u0000-\u001f]/g, "_")
    .replace(/[. ]+$/g, "")
    .trim()
    .slice(0, 120);
  return safe || "paper";
}

export function formatBibTeX(paper: CitationPaper): string {
  const fields: Array<[string, string | null]> = [
    ["author", paper.authors.map(authorName).filter(Boolean).join(" and ") || null],
    ["title", present(paper.title)],
    ["year", present(paper.year)],
    ["howpublished", present(paper.venue)],
    ["doi", present(paper.doi)?.replace(/^https?:\/\/(dx\.)?doi\.org\//i, "") ?? null],
  ];
  const entries = fields
    .filter((entry): entry is [string, string] => entry[1] !== null)
    .map(([key, value]) => `  ${key} = {${escapeBibTeXValue(value)}},`);
  if (entries.length) entries[entries.length - 1] = entries[entries.length - 1].replace(/,$/, "");
  return `@misc{${generateCitationKey(paper)},\n${entries.join("\n")}\n}`;
}
