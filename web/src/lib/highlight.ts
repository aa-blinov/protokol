import type { Entity } from "../api";
import { t } from "./i18n";

export interface Hit {
  start: number;
  end: number;
  index?: number;
}

export interface TextPiece {
  kind: "plain" | "entity" | "hit" | "token";
  text: string;
  chip?: string;
  title?: string;
  hitIndex?: number;
  current?: boolean;
}

export const MAX_HITS = 200;

const KNOWN_CHIP_TYPES = new Set([
  "PERSON",
  "ADDRESS",
  "PHONE",
  "EMAIL",
  "URL",
  "IP",
  "PASSPORT",
  "INN",
  "SNILS",
  "OMS",
  "CARD",
  "DRIVER_LICENSE",
  "MILITARY_ID",
  "BIRTH_CERTIFICATE",
  "SECRET",
  "OGRNIP",
  "ORG_ID",
]);

export function chipClass(type: string): string {
  return KNOWN_CHIP_TYPES.has(type) ? `chip chip-${type}` : "chip chip-OTHER";
}

export function findHits(text: string, query: string): Hit[] {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  const hay = text.toLowerCase();
  const hits: Hit[] = [];
  let pos = 0;
  while (hits.length < MAX_HITS) {
    const at = hay.indexOf(q, pos);
    if (at === -1) break;
    hits.push({ start: at, end: at + q.length });
    pos = at + q.length;
  }
  return hits;
}

export function buildHighlightedPieces(
  text: string,
  entities: Entity[],
  hits: Hit[],
  current: number,
): TextPiece[] {
  const sortedEnts = [...entities].sort((a, b) => a.start - b.start);
  const sortedHits = [...hits].sort((a, b) => a.start - b.start);
  const boundaries = new Set<number>([0, text.length]);
  for (const e of sortedEnts) {
    if (e.start >= 0 && e.end <= text.length && e.end > e.start) {
      boundaries.add(e.start);
      boundaries.add(e.end);
    }
  }
  for (const h of sortedHits) {
    if (h.start >= 0 && h.end <= text.length && h.end > h.start) {
      boundaries.add(h.start);
      boundaries.add(h.end);
    }
  }
  const points = [...boundaries].sort((a, b) => a - b);
  const pieces: TextPiece[] = [];
  for (let i = 0; i < points.length - 1; i++) {
    const s = points[i];
    const e = points[i + 1];
    const slice = text.slice(s, e);
    if (!slice) continue;
    const ent = sortedEnts.find((item) => item.start <= s && e <= item.end);
    const hitPos = sortedHits.findIndex((item) => item.start <= s && e <= item.end);
    const hit = hitPos >= 0 ? sortedHits[hitPos] : null;
    const hitIdx = hit ? (hit.index ?? hitPos) : undefined;
    if (ent) {
      pieces.push({
        kind: "entity",
        text: slice,
        chip: chipClass(ent.type),
        title: `${ent.token} (${ent.type})`,
        hitIndex: hitIdx,
        current: hitIdx !== undefined && hitIdx === current,
      });
    } else if (hit) {
      pieces.push({
        kind: "hit",
        text: slice,
        hitIndex: hitIdx,
        current: hitIdx === current,
      });
    } else {
      pieces.push({ kind: "plain", text: slice });
    }
  }
  return pieces;
}

const TOKEN_RE = /\[([A-Z_]+_\d+)(?:\|[a-z]+)?\]/g;

/** The masked text as chips. `reveal` puts the real value into each chip's tooltip; the
 *  previews of what the model is sent leave it off, so that the one view meant to show
 *  "what leaves" does not also show, on hover, everything that does not. */
export function buildMaskedPieces(
  text: string,
  entityMap: Record<string, string>,
  reveal = false,
): TextPiece[] {
  const pieces: TextPiece[] = [];
  let cursor = 0;
  TOKEN_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = TOKEN_RE.exec(text)) !== null) {
    if (match.index > cursor) {
      pieces.push({ kind: "plain", text: text.slice(cursor, match.index) });
    }
    const token = match[1];
    const type = token.replace(/_\d+$/, "");
    const orig = entityMap[token];
    pieces.push({
      kind: "token",
      text: match[0],
      chip: chipClass(type),
      title: !orig ? t("Неизвестная метка") : reveal ? `${token} → ${orig}` : token,
    });
    cursor = match.index + match[0].length;
  }
  if (cursor < text.length) {
    pieces.push({ kind: "plain", text: text.slice(cursor) });
  }
  return pieces;
}
