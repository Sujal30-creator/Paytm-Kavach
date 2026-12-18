export function validateHostedApiBaseUrl(
  value: string | undefined,
): { ok: true; origin: string } | { ok: false; reason: string };
export function hostedBuild(env: Record<string, string | undefined>): boolean;
