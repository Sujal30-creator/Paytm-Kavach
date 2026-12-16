/**
 * Input rules for the payment request screen. They mirror the backend limits so the customer hears about a problem
 * before sending. The backend stays authoritative: it re-checks everything.
 *
 * Nothing here changes what the customer typed. Text is never trimmed, truncated or rewritten for display. The
 * journey sends `text.trim()` (the backend trims too), and an over-long message is refused, not shortened.
 */
export const MAX_TEXT_CHARS = 4000;
export const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
export const ACCEPTED_IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp"] as const;
/** The counter turns to a warning at this share of the limit. */
const NEAR_LIMIT_SHARE = 0.9;
/** Characters as the backend counts them (Unicode code points), not UTF-16 units. */
export function countCharacters(text: string): number {
  let count = 0;
  for (const _ of text) count += 1; // eslint-disable-line @typescript-eslint/no-unused-vars
  return count;
}
export type MessageProblem = "empty" | "too_long";
export type MessageCheck = { ok: true; characters: number } | { ok: false; reason: MessageProblem; characters: number };
export function checkMessage(text: string, limit: number = MAX_TEXT_CHARS): MessageCheck {
  const characters = countCharacters(text.trim());
  if (characters === 0) return { ok: false, reason: "empty", characters };
  if (characters > limit) return { ok: false, reason: "too_long", characters };
  return { ok: true, characters };
}
export type CounterState = "normal" | "near" | "over";
export function counterState(characters: number, limit: number = MAX_TEXT_CHARS): CounterState {
  if (characters > limit) return "over";
  if (characters >= Math.floor(limit * NEAR_LIMIT_SHARE)) return "near";
  return "normal";
}
export type ImageProblem = "missing" | "type" | "size" | "empty_file";
export type ImageCheck = { ok: true } | { ok: false; reason: ImageProblem };
/** Type and size as the browser reports them. The backend checks the real content and the dimensions. */
export function checkImageFile(file: { type: string; size: number } | null): ImageCheck {
  if (!file) return { ok: false, reason: "missing" };
  if (!(ACCEPTED_IMAGE_TYPES as readonly string[]).includes(file.type)) return { ok: false, reason: "type" };
  if (file.size <= 0) return { ok: false, reason: "empty_file" };
  if (file.size > MAX_IMAGE_BYTES) return { ok: false, reason: "size" };
  return { ok: true };
}
/** "1.2 MiB", "340 KiB". Binary units, to match the "5 MiB" limit shown to the customer. */
export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KiB`;
  const mebibytes = bytes / (1024 * 1024);
  return `${mebibytes.toFixed(mebibytes < 10 ? 1 : 0)} MiB`;
}
const FILE_TYPE_NAMES: Record<string, string> = { "image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WebP" };
export function fileTypeName(mime: string): string {
  return FILE_TYPE_NAMES[mime] ?? mime;
}
/**
 * The key the mock backend uses to recognise a sample. The backend first normalises the text (NFC, control
 * characters other than newline and tab removed), then builds a key: NFC, whitespace collapsed, trimmed, case-folded.
 * Matching on the key is exact. There is no fuzzy matching, so one changed word is not recognised.
 * `toLowerCase` stands in for Python's `casefold`. They agree for the documented samples.
 */
export function sampleMatchKey(text: string): string {
  return text
    .normalize("NFC")
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}
export function sameSampleText(a: string, b: string): boolean {
  return sampleMatchKey(a) === sampleMatchKey(b);
}
