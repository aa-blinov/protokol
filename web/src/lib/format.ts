import type { AnalysisResult, EstimateResult, Session } from "../api";

export const PRODUCT_NAME = "Протокол";
export const THEME_KEY = "protokol.theme";

export function cleanSessionTitle(name: string): string {
  return name.replace(/\.(wav|mp3|m4a|ogg|flac|mp4|webm)$/i, "");
}

export function formatCount(value: number): string {
  return value.toLocaleString("ru-RU");
}

export function pluralRu(n: number, one: string, few: string, many: string): string {
  const abs = Math.abs(n) % 100;
  const mod10 = abs % 10;
  if (abs >= 11 && abs <= 19) return many;
  if (mod10 === 1) return one;
  if (mod10 >= 2 && mod10 <= 4) return few;
  return many;
}

export function humanDuration(seconds: number): string {
  const total = Math.max(0, Math.round(seconds));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return m ? `${m} мин ${s} с` : `${s} с`;
}

export function clock(seconds: number): string {
  const total = Math.max(0, Math.round(seconds));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

// A live caption arrives as one text for a whole twenty-second chunk, and two
// people talking on the same channel land in it as one paragraph: "…хватит
// денег. Ну, тут просто…" reads as a single run-on line in a panel meant to be
// scanned. Each sentence therefore gets its own line.
//
// The rule is deliberately timid, because a wrong break is worse than a missed
// one, and the speech recognizer writes numbers as digits: «в 1830 г. Потом»,
// «А. С. Пушкин», «руб. 15 марта» must not be torn apart. A break is taken after
// a stop (with its closing quote or bracket) and a space when the next word
// starts with a capital, and the word before the stop is neither an initial nor
// a known abbreviation. A dash always starts a new line.
//
// The scan is written by hand rather than as one split: a lookbehind literal
// would be shorter, but the interface is also served from a container to plain
// browsers, and any engine older than Safari 16.4 throws on it at parse time,
// taking the whole bundle down with it.
const SENTENCE_STOP = /[.!?…]+[»”"')\]]*\s+/g;
const NEXT_SENTENCE = /^[«"(—–]?[A-ZА-ЯЁ]/;
const LEADING_DASH = /^[—–-]\s/;

// Units and the usual Russian truncations. Anything else shorter than three
// letters is treated as an initial.
// Compared without the dots, so «т. д.», «т.д» and «тд» all count as one entry.
const ABBREVIATIONS = new Set([
  "г", "гг", "стр", "рис", "см", "др", "пр", "руб", "коп", "им", "ул", "тыс",
  "млн", "млрд", "мин", "сек", "напр", "тов", "проф", "акад", "доц", "ио",
  "тд", "тп", "те", "тк",
]);

function lastWord(before: string): string {
  const parts = before.trimEnd().split(/[\s«"'(\[]+/);
  return (parts[parts.length - 1] ?? "").replace(/[.,!?…]+$/, "");
}

function endsSentence(line: string, after: string): boolean {
  if (LEADING_DASH.test(after)) return true;
  if (!NEXT_SENTENCE.test(after)) return false;
  const word = lastWord(line);
  if (/^[A-Za-zА-ЯЁа-яё]$/.test(word)) return false; // an initial: «А. С. Пушкин»
  return !ABBREVIATIONS.has(word.toLowerCase().replace(/\./g, ""));
}

export function captionLines(text: string): string[] {
  const lines: string[] = [];
  let start = 0;
  SENTENCE_STOP.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = SENTENCE_STOP.exec(text)) !== null) {
    const stopEnd = match.index + match[0].trimEnd().length;
    const after = text.slice(match.index + match[0].length);
    if (!endsSentence(text.slice(start, match.index), after)) continue;
    const line = text.slice(start, stopEnd).trim();
    if (line) lines.push(line);
    start = match.index + match[0].length;
  }
  const tail = text.slice(start).trim();
  if (tail) lines.push(tail);
  return lines;
}

export function transcriptText(analysis: AnalysisResult): string {
  if (analysis.segments.length === 0) return analysis.transcript;
  return analysis.segments
    .map((segment) => `[${clock(segment.start)}] ${segment.label || `Спикер ${segment.speaker + 1}`}: ${segment.text}`)
    .join("\n");
}

export function buildReport(session: Session, labels: Record<string, string>): string {
  const { analysis, summaries } = session;
  const made = Object.entries(summaries);
  const blocks = [
    [
      `${PRODUCT_NAME}: расшифровка встречи`,
      `Файл: ${session.name}`,
      `Дата: ${new Date(session.createdAt).toLocaleString("ru-RU")}`,
      `Длительность: ${humanDuration(analysis.duration_sec)}`,
      ...(made.length
        ? [`Модель: ${[...new Set(made.map(([, s]) => s.llm_model))].join(", ")}`]
        : []),
    ],
    ...(session.notes?.length
      ? [["ПОМЕТКИ СО ЗВОНКА", ...session.notes.map((n) => `[${clock(n.timeSec)}] ${n.text}`)]]
      : []),
    ...made.map(([mode, s]) => [`ВЫЖИМКА: ${labels[mode] ?? mode}`, s.reply_unmasked]),
    ["ОРИГИНАЛ ВСТРЕЧИ", transcriptText(analysis)],
    ...(Object.keys(analysis.entity_map).length
      ? [
          [
            "ЧТО СКРЫТО",
            ...Object.entries(analysis.entity_map).map(([token, value]) => `${token} → ${value}`),
          ],
        ]
      : []),
  ];
  return blocks.map((block) => block.join("\n").trim()).join("\n\n").trim() + "\n";
}

export function buildMarkdownReport(session: Session, labels: Record<string, string>): string {
  const { analysis, summaries } = session;
  const made = Object.entries(summaries);
  const meta = [
    `- **Файл:** ${session.name}`,
    `- **Дата:** ${new Date(session.createdAt).toLocaleString("ru-RU")}`,
    `- **Длительность:** ${humanDuration(analysis.duration_sec)}`,
    ...(made.length
      ? [`- **Модель:** ${[...new Set(made.map(([, s]) => s.llm_model))].join(", ")}`]
      : []),
  ];
  const blocks = [
    [`# ${session.name}`, "", ...meta].join("\n"),
    ...(session.notes?.length
      ? [
          [
            "## Пометки со звонка",
            "",
            ...session.notes.map((n) => `- \`${clock(n.timeSec)}\` ${n.text}`),
          ].join("\n"),
        ]
      : []),
    ...made.map(([mode, s]) => `## Выжимка: ${labels[mode] ?? mode}\n\n${s.reply_unmasked.trim()}`),
    `## Оригинал встречи\n\n${transcriptText(analysis)}`,
    ...(Object.keys(analysis.entity_map).length
      ? [
          [
            "## Что скрыто",
            "",
            ...Object.entries(analysis.entity_map).map(([token, value]) => `- \`${token}\` → ${value}`),
          ].join("\n"),
        ]
      : []),
  ];
  return blocks.join("\n\n").trim() + "\n";
}

export function downloadText(filename: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export function formatMoney(amount: number | null, currency: string): string {
  if (amount === null) return "—";
  if (amount === 0) return `0 ${currency}`;
  if (amount < 0.01) return `<0.01 ${currency}`;
  return `${amount.toFixed(2)} ${currency}`;
}

export function formatEstimateLine(estimate: EstimateResult | null): string {
  if (!estimate) return "Считаем стоимость…";
  const req =
    estimate.requests > 1
      ? `${estimate.requests} ${pluralRu(estimate.requests, "запрос", "запроса", "запросов")}, `
      : "";
  const cost =
    estimate.total !== null ? `~${formatMoney(estimate.total, estimate.currency)}` : "цена неизвестна";
  return `${req}~${formatCount(estimate.tokens_in)} токенов, ${cost}`;
}

export function formatActualCost(
  cost: { input: number | null; output: number | null; total: number | null },
  tokensIn: number | null,
  tokensOut: number | null,
): string {
  const parts: string[] = [];
  if (tokensIn !== null || tokensOut !== null) {
    parts.push(`${formatCount((tokensIn ?? 0) + (tokensOut ?? 0))} токенов`);
  }
  if (cost.total !== null) {
    parts.push(formatMoney(cost.total, "USD"));
  }
  return parts.join(", ");
}
