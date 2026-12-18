// Build guard for the public API address. NEXT_PUBLIC_API_BASE_URL is inlined into the browser bundle at build
// time, so a hosted build without it would silently call http://localhost:8000. This check runs before
// `next build` (npm "prebuild"). It is enforced only for hosted builds (Vercel sets VERCEL=1) or when
// KAVACH_REQUIRE_PUBLIC_API=1 is set; ordinary local, loopback browser-test and local production builds are unchanged.

const LOOPBACK = /^(localhost|127(?:\.\d{1,3}){3}|0\.0\.0\.0|\[::1?\]|::1?)$/i;

/**
 * Validate a hosted backend origin, for example "https://kavach-api-demo.onrender.com".
 * @param {string | undefined} value
 * @returns {{ ok: true, origin: string } | { ok: false, reason: string }}
 */
export function validateHostedApiBaseUrl(value) {
  if (value === undefined || value.trim() === "") {
    return { ok: false, reason: "NEXT_PUBLIC_API_BASE_URL is not set. Set it to the Render backend origin, for example https://<service>.onrender.com" };
  }
  const raw = value.trim();
  let url;
  try {
    url = new URL(raw);
  } catch {
    return { ok: false, reason: `NEXT_PUBLIC_API_BASE_URL is not a valid URL: ${JSON.stringify(raw)}` };
  }
  if (url.protocol !== "https:") {
    return { ok: false, reason: "NEXT_PUBLIC_API_BASE_URL must use https:// for a hosted build" };
  }
  if (LOOPBACK.test(url.hostname) || url.hostname.endsWith(".localhost")) {
    return { ok: false, reason: "NEXT_PUBLIC_API_BASE_URL points to localhost or a loopback address" };
  }
  if (url.username || url.password) {
    return { ok: false, reason: "NEXT_PUBLIC_API_BASE_URL must not contain credentials" };
  }
  if (url.search || url.hash || raw.includes("?") || raw.includes("#")) {
    return { ok: false, reason: "NEXT_PUBLIC_API_BASE_URL must not have a query or fragment" };
  }
  if (url.pathname !== "/" && url.pathname !== "") {
    return { ok: false, reason: `NEXT_PUBLIC_API_BASE_URL must be the backend origin only, without a path (found ${JSON.stringify(url.pathname)}; do not add /api/v1)` };
  }
  return { ok: true, origin: url.origin };
}

/**
 * @param {Record<string, string | undefined>} env
 * @returns {boolean} whether the hosted rules apply to this build
 */
export function hostedBuild(env) {
  return env.VERCEL === "1" || env.KAVACH_REQUIRE_PUBLIC_API === "1";
}
