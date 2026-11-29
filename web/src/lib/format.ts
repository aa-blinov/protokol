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
// scanned. Each sentence therefore gets its own line, and the break is only
// taken before a capital letter, a digit or an opening quote, so "т. е." and
// "GTA 5" stay whole.
const SENTENCE_BREAK = /(?<=[.!?…])\s+(?=[«"(—–]?[A-ZА-ЯЁ0-9])/;

export function captionLines(text: string): string[] {
  return text
    .split(SENTENCE_BREAK)
    .map((line) => line.trim())
    .filter(Boolean);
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
