/** Safe plain-text / lightweight markdown line & inline parser preventing raw HTML or script injection. */

export interface SafeMarkdownLine {
  kind: "heading" | "bullet" | "paragraph";
  level?: number;
  text: string;
}

export type SafeInlineToken =
  | { kind: "text"; text: string }
  | { kind: "code"; text: string }
  | { kind: "bold"; children: SafeInlineToken[] }
  | { kind: "italic"; children: SafeInlineToken[] };

export function parseSafeInlineTokens(input: string, depth = 0): SafeInlineToken[] {
  if (!input) return [];
  if (depth >= 3) return [{ kind: "text", text: input }];

  const tokens: SafeInlineToken[] = [];
  let remaining = input;

  while (remaining.length > 0) {
    const codeMatch = /`([^`\n]+)`/.exec(remaining);
    const boldMatch = /\*\*([^\n]+?)\*\*/.exec(remaining);
    const italicMatch = /(?:^|[^*])\*([^*\n]+?)\*/.exec(remaining);

    const candidates: Array<{ kind: "code" | "bold" | "italic"; idx: number; fullLen: number; inner: string }> = [];
    if (codeMatch) {
      candidates.push({
        kind: "code",
        idx: codeMatch.index,
        fullLen: codeMatch[0].length,
        inner: codeMatch[1] ?? "",
      });
    }
    if (boldMatch) {
      candidates.push({
        kind: "bold",
        idx: boldMatch.index,
        fullLen: boldMatch[0].length,
        inner: boldMatch[1] ?? "",
      });
    }
    if (italicMatch) {
      const leadOffset = italicMatch[0].startsWith("*") ? 0 : 1;
      candidates.push({
        kind: "italic",
        idx: italicMatch.index + leadOffset,
        fullLen: italicMatch[0].length - leadOffset,
        inner: italicMatch[1] ?? "",
      });
    }

    if (candidates.length === 0) {
      tokens.push({ kind: "text", text: remaining });
      break;
    }

    candidates.sort((a, b) => a.idx - b.idx);
    const first = candidates[0]!;

    if (first.idx > 0) {
      tokens.push({ kind: "text", text: remaining.slice(0, first.idx) });
    }

    if (first.kind === "code") {
      tokens.push({ kind: "code", text: first.inner });
    } else if (first.kind === "bold") {
      tokens.push({ kind: "bold", children: parseSafeInlineTokens(first.inner, depth + 1) });
    } else {
      tokens.push({ kind: "italic", children: parseSafeInlineTokens(first.inner, depth + 1) });
    }

    remaining = remaining.slice(first.idx + first.fullLen);
  }

  return tokens;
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
