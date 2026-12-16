import type { AnalysisResult, EstimateResult, Session } from "../api";
import { get } from "svelte/store";
import { locale, t, tn } from "./i18n";

export const PRODUCT_NAME = "Protokol";
export const THEME_KEY = "protokol.theme";

export function cleanSessionTitle(name: string): string {
  return name.replace(/\.(wav|mp3|m4a|ogg|flac|mp4|webm)$/i, "");
}

/** The locale for dates and numbers. `en-GB`, not `en-US`: the day comes first, so a
 *  recording from the third of April is not read as the fourth of March. */
export function localeCode(): string {
  return get(locale) === "ru" ? "ru-RU" : "en-GB";
}

export function formatCount(value: number): string {
  return value.toLocaleString(get(locale) === "ru" ? "ru-RU" : "en-US");
}

/** The label of a speaker as data: renaming compares this string and the history
 *  keeps it, so it stays in the words the API wrote. */
export function speakerIdentity(segment: { label?: string | null; speaker: number }): string {
  return segment.label || `Спикер ${segment.speaker + 1}`;
}

/** The same label as it goes on the screen. `Вы`, `Собеседник` and `У микрофона 2`
 *  are the API's own words, and a name a person typed passes through untouched. */
export function speakerLabel(label: string | null | undefined, speaker: number): string {
  const text = (label ?? "").trim();
  if (!text) return t("Спикер {n}", { n: speaker + 1 });
  const numbered = /^(Собеседник|У микрофона|Спикер)\s*(\d+)$/.exec(text);
  if (numbered) return t(`${numbered[1]} {n}`, { n: Number(numbered[2]) });
  if (text === "Вы" || text === "Собеседник") return t(text);
  return text;
}

export function humanDuration(seconds: number): string {
  const total = Math.max(0, Math.round(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const hour = tn(h, ["ч", "ч", "ч"], ["h", "h"]);
  const minute = tn(m, ["мин", "мин", "мин"], ["min", "min"]);
  const second = tn(s, ["с", "с", "с"], ["s", "s"]);
  if (h) return `${h} ${hour} ${m} ${minute} ${s} ${second}`;
  return m ? `${m} ${minute} ${s} ${second}` : `${s} ${second}`;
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
    .map((segment) => `[${clock(segment.start)}] ${speakerLabel(segment.label, segment.speaker)}: ${segment.text}`)
    .join("\n");
}

/** What goes into an exported file.
 *
 *  `names` is the document as it is on screen: the real names, the restored summaries and
 *  the table of substitutions. `masked` is the text the model saw — placeholders instead
 *  of names, the masked replies, no table, and none of the person's own notes (typed by
 *  hand, they never went through the masking). The meeting name stays as it is. */
export type ExportKind = "names" | "masked";

export function buildReport(
  session: Session,
  labels: Record<string, string>,
  kind: ExportKind = "names",
): string {
  const { analysis, summaries } = session;
  const made = Object.entries(summaries);
  const masked = kind === "masked";
  const blocks = [
    [
      `${t(PRODUCT_NAME)}: ${masked ? t("обезличенная расшифровка встречи") : t("расшифровка встречи")}`,
      `${t("Файл:")} ${session.name}`,
      `${t("Дата:")} ${sessionDate(session.createdAt)}`,
      `${t("Длительность:")} ${humanDuration(analysis.duration_sec)}`,
      ...(made.length
        ? [`${t("Модель:")} ${[...new Set(made.map(([, s]) => s.llm_model))].join(", ")}`]
        : []),
      masked
        ? t("Метки вместо личных данных; таблицы замен в файле нет.")
        : t("Содержит имена и номера в открытом виде."),
    ],
    ...(!masked && session.notes?.length
      ? [[t("ПОМЕТКИ СО ЗВОНКА"), ...session.notes.map((n) => `[${clock(n.timeSec)}] ${n.text}`)]]
      : []),
    ...made.map(([mode, s]) => [`${t("ВЫЖИМКА:")} ${labels[mode] ?? mode}`, masked ? s.reply : s.reply_unmasked]),
    masked ? [t("ОБЕЗЛИЧЕННЫЙ ТЕКСТ"), analysis.masked_text] : [t("ОРИГИНАЛ ВСТРЕЧИ"), transcriptText(analysis)],
    ...(!masked && Object.keys(analysis.entity_map).length
      ? [
          [
            t("ЧТО СКРЫТО"),
            ...Object.entries(analysis.entity_map).map(([token, value]) => `${token} → ${value}`),
          ],
        ]
      : []),
  ];
  return blocks.map((block) => block.join("\n").trim()).join("\n\n").trim() + "\n";
}

export function buildMarkdownReport(
  session: Session,
  labels: Record<string, string>,
  kind: ExportKind = "names",
): string {
  const { analysis, summaries } = session;
  const made = Object.entries(summaries);
  const masked = kind === "masked";
  const meta = [
    `- **${t("Файл:")}** ${session.name}`,
    `- **${t("Дата:")}** ${sessionDate(session.createdAt)}`,
    `- **${t("Длительность:")}** ${humanDuration(analysis.duration_sec)}`,
    ...(made.length
      ? [`- **${t("Модель:")}** ${[...new Set(made.map(([, s]) => s.llm_model))].join(", ")}`]
      : []),
    `- ${masked ? t("Метки вместо личных данных; таблицы замен в файле нет.") : t("Содержит имена и номера в открытом виде.")}`,
  ];
  const blocks = [
    [`# ${session.name}`, "", ...meta].join("\n"),
    ...(!masked && session.notes?.length
      ? [
          [
            `## ${t("Пометки со звонка")}`,
            "",
            ...session.notes.map((n) => `- \`${clock(n.timeSec)}\` ${n.text}`),
          ].join("\n"),
        ]
      : []),
    ...made.map(
      ([mode, s]) => `## ${t("Выжимка:")} ${labels[mode] ?? mode}\n\n${(masked ? s.reply : s.reply_unmasked).trim()}`,
    ),
    masked
      ? `## ${t("Обезличенный текст")}\n\n${analysis.masked_text}`
      : `## ${t("Оригинал встречи")}\n\n${transcriptText(analysis)}`,
    ...(!masked && Object.keys(analysis.entity_map).length
      ? [
          [
            `## ${t("Что скрыто")}`,
            "",
            ...Object.entries(analysis.entity_map).map(([token, value]) => `- \`${token}\` → ${value}`),
          ].join("\n"),
        ]
      : []),
  ];
  return blocks.join("\n\n").trim() + "\n";
}

/** The date of a recording, in the language of the window and never in a format
 *  that reads the second of a date as the day of a month. */
export function sessionDate(iso: string): string {
  return new Date(iso).toLocaleString(localeCode());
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
  if (!estimate) return t("Считаем стоимость…");
  const req =
    estimate.requests > 1
      ? `${estimate.requests} ${tn(estimate.requests, ["запрос", "запроса", "запросов"], ["request", "requests"])}, `
      : "";
  const cost =
    estimate.total !== null ? `~${formatMoney(estimate.total, estimate.currency)}` : t("цена неизвестна");
  const tokens = tn(estimate.tokens_in, ["токен", "токена", "токенов"], ["token", "tokens"]);
  return `${req}~${formatCount(estimate.tokens_in)} ${tokens}, ${cost}`;
}

export function formatActualCost(
  cost: { input: number | null; output: number | null; total: number | null },
  tokensIn: number | null,
  tokensOut: number | null,
): string {
  const parts: string[] = [];
  if (tokensIn !== null || tokensOut !== null) {
    const count = (tokensIn ?? 0) + (tokensOut ?? 0);
    parts.push(`${formatCount(count)} ${tn(count, ["токен", "токена", "токенов"], ["token", "tokens"])}`);
  }
  if (cost.total !== null) {
    parts.push(formatMoney(cost.total, "USD"));
  }
  return parts.join(", ");
}
