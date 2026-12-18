// npm "prebuild": fail a hosted build early and clearly when the public API address is unusable.
import { hostedBuild, validateHostedApiBaseUrl } from "./apiBaseUrlGuard.mjs";

if (hostedBuild(process.env)) {
  const result = validateHostedApiBaseUrl(process.env.NEXT_PUBLIC_API_BASE_URL);
  if (!result.ok) {
    console.error(`\n[kavach] Build stopped: ${result.reason}\n`);
    process.exit(1);
  }
  console.log(`[kavach] Hosted build: API origin ${result.origin}`);
}
