export function warningVoice<T extends {lang: string; localService: boolean}>(
  voices: readonly T[], language: "hi" | "en",
): T | undefined {
  const tag = (v: T) => v.lang.toLowerCase().replaceAll("_", "-");
  const matches = voices.filter(v => tag(v).split("-")[0] === language);
  const exact = matches.filter(v => tag(v) === language + "-in");
  return exact.find(v => v.localService) ?? exact[0] ?? matches.find(v => v.localService) ?? matches[0];
}
