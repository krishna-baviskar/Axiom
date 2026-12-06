/** Safe plain-text / lightweight markdown line parser preventing raw HTML or script injection. */

export interface SafeMarkdownLine {
  kind: "heading" | "bullet" | "paragraph";
  level?: number;
  text: string;
}

export function parseSafeMarkdownLines(markdown: string): SafeMarkdownLine[] {
  const clean = (markdown || "").replace(/<\s*script[^>]*>.*?<\s*\/\s*script\s*>/gis, "");
  const lines = clean.split(/\r?\n/);
  const out: SafeMarkdownLine[] = [];

  for (const raw of lines) {
    const trimmed = raw.trim();
    if (!trimmed) continue;
    const hMatch = /^(#{1,4})\s+(.*)$/.exec(trimmed);
    if (hMatch) {
      out.push({ kind: "heading", level: (hMatch[1] ?? "#").length, text: hMatch[2] ?? "" });
      continue;
    }
    const bMatch = /^[-*]\s+(.*)$/.exec(trimmed);
    if (bMatch) {
      out.push({ kind: "bullet", text: bMatch[1] ?? "" });
      continue;
    }
    out.push({ kind: "paragraph", text: trimmed });
  }
  return out;
}
