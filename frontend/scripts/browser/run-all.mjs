// Runs the browser suites one after another: node scripts/browser/run-all.mjs [suite ...]
// Default order: prevent, protect, protect-edit, resolve, journeys, responsive, unified, guided, readiness.
// Exit code 1 if any suite failed.
import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ALL = ["prevent", "protect", "protect-edit", "resolve", "journeys", "responsive", "unified", "guided", "readiness"];
const suites = process.argv.length > 2 ? process.argv.slice(2) : ALL;
let failed = 0;
for (const suite of suites) {
  if (!ALL.includes(suite)) {
    console.error(`Unknown suite: ${suite}. Choose from ${ALL.join(", ")}.`);
    process.exit(2);
  }
  console.log(`\n=== ${suite} ===`);
  const run = spawnSync(process.execPath, [path.join(HERE, `${suite}.mjs`)], { stdio: "inherit", env: process.env });
  if (run.status !== 0) failed += 1;
}
console.log(failed ? `\n${failed} suite(s) failed` : "\nAll suites passed");
process.exit(failed ? 1 : 0);
