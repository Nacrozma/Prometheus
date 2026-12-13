// Screenshots of restart recovery in Mission Control, rendered by the harness (visual QA). Needs a Vite dev server:
//   npx vite --port 5179 &   then   node tests/visual/recovery-shots.mjs <out-dir>
import fs from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(import.meta.url)("playwright");
const out = process.argv[2] ?? "test-results/recovery";
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
let failed = false;
for (const [name, scene, w, h] of [
  ["recovery-01-uncertain", "unchecked", 1440, 900],
  ["recovery-02-checked", "checked", 1440, 900],
  ["recovery-03-decided", "decided", 1440, 900],
  ["recovery-04-checked-1280x800", "checked", 1280, 800],
]) {
  const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  await page.goto(`http://localhost:5179/tests/visual/recovery-harness.html?scene=${scene}`);
  await page.waitForTimeout(900);
  if (scene === "decided") await page.getByText("files.create").click();
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${out}/${name}.png` });
  if (errors.length) failed = true;
  console.log(name, errors.length ? `ERRORS: ${errors.join(" | ")}` : "ok");
  await page.close();
}
await browser.close();
process.exit(failed ? 1 : 0);
