import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { hostedBuild, validateHostedApiBaseUrl } from "../../scripts/apiBaseUrlGuard.mjs";

const SCRIPT = fileURLToPath(new URL("../../scripts/check-api-base-url.mjs", import.meta.url));

describe("hosted build guard for NEXT_PUBLIC_API_BASE_URL", () => {
  it("accepts an HTTPS backend origin, with or without a trailing slash", () => {
    assert.deepEqual(validateHostedApiBaseUrl("https://kavach-api-demo.onrender.com"), {
      ok: true,
      origin: "https://kavach-api-demo.onrender.com",
    });
    assert.equal(validateHostedApiBaseUrl("https://kavach-api-demo.onrender.com/").ok, true);
  });

  for (const [label, value] of [
    ["missing", undefined],
    ["blank", "  "],
    ["invalid", "not a url"],
    ["plain HTTP", "http://kavach-api-demo.onrender.com"],
    ["localhost", "https://localhost:8000"],
    ["loopback IPv4", "https://127.0.0.1:54672"],
    ["loopback IPv6", "https://[::1]:8000"],
    ["an /api/v1 suffix", "https://kavach-api-demo.onrender.com/api/v1"],
    ["a query", "https://kavach-api-demo.onrender.com?x=1"],
    ["a fragment", "https://kavach-api-demo.onrender.com#top"],
    ["credentials", "https://user:pass@kavach-api-demo.onrender.com"],
  ] as const) {
    it(`rejects ${label}`, () => {
      const result = validateHostedApiBaseUrl(value);
      assert.equal(result.ok, false);
      assert.ok(!result.ok && result.reason.includes("NEXT_PUBLIC_API_BASE_URL"));
    });
  }

  it("applies only to hosted builds (VERCEL=1) or when explicitly required", () => {
    assert.equal(hostedBuild({}), false);
    assert.equal(hostedBuild({ VERCEL: "1" }), true);
    assert.equal(hostedBuild({ KAVACH_REQUIRE_PUBLIC_API: "1" }), true);
  });

  it("the prebuild script fails a hosted build with a clear message and passes a local one", () => {
    const base = { PATH: process.env.PATH ?? "" } as unknown as NodeJS.ProcessEnv;
    const hostedBad = spawnSync(process.execPath, [SCRIPT], {
      env: { ...base, VERCEL: "1", NEXT_PUBLIC_API_BASE_URL: "http://127.0.0.1:54672" },
      encoding: "utf8",
    });
    assert.equal(hostedBad.status, 1);
    assert.match(hostedBad.stderr, /Build stopped: NEXT_PUBLIC_API_BASE_URL must use https/);
    const hostedGood = spawnSync(process.execPath, [SCRIPT], {
      env: { ...base, VERCEL: "1", NEXT_PUBLIC_API_BASE_URL: "https://kavach-api-demo.onrender.com" },
      encoding: "utf8",
    });
    assert.equal(hostedGood.status, 0);
    const local = spawnSync(process.execPath, [SCRIPT], {
      env: { ...base, NEXT_PUBLIC_API_BASE_URL: "http://127.0.0.1:54672" },
      encoding: "utf8",
    });
    assert.equal(local.status, 0);
  });
});
