import type { Language } from "@/lib/types";

/** A server timestamp shown in India time, in the interface language. The raw value is shown if it cannot be read. */
export function formatDateTime(value: string, language: Language): string {
  const parsed = Date.parse(value);
  if (Number.isNaN(parsed)) return value;
  return new Intl.DateTimeFormat(language === "hi" ? "hi-IN" : "en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Asia/Kolkata",
  }).format(parsed);
}
