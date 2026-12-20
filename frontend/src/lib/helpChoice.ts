// Accept one exact label or one option number. Never infer consent from free text.
const numbers = [
  ["one", "एक"],
  ["two", "दो"],
  ["three", "तीन"],
  ["four", "चार"],
  ["five", "पाँच", "पांच"],
  ["six", "छह", "छः"],
  ["seven", "सात"],
  ["eight", "आठ"],
  ["nine", "नौ"],
  ["ten", "दस"],
];
function clean(s: string) {
  return s
    .normalize("NFC")
    .trim()
    .toLowerCase()
    .replace(/[.!?।]+$/u, "")
    .trim()
    .replace(/[०-९]/gu, (c) => String(c.charCodeAt(0) - 2406));
}
export function helpChoice(input: string, labels: string[]): number | null {
  const text = clean(input);
  if (!text) return null;
  const token = text.replace(/^(?:option|number|विकल्प|नंबर)\s+/u, "");
  const hits = labels.flatMap((label, i) =>
    clean(label) === text || String(i + 1) === token || numbers[i]?.includes(token) ? [i] : [],
  );
  return hits.length === 1 ? hits[0] : null;
}
