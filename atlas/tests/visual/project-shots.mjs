// Screenshots of the 1.0 project workspace rendered by the harness (visual QA). Needs a Vite dev server:
//   npx vite --port 5179 &   then   node tests/visual/project-shots.mjs <out-dir>
import fs from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(import.meta.url)("playwright");
const out = process.argv[2] ?? "test-results/projects";
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
const scenes = [
  ["projects-01-list", 1440, 900, false, false, false],
  ["projects-02-workspace", 1440, 900, false, true, false],
  ["projects-03-workspace-full", 1440, 900, false, true, true],
  ["projects-04-workspace-1280x800", 1280, 800, false, true, false],
  ["projects-05-empty", 1440, 900, true, false, false],
];
let failed = false;
for (const [name, w, h, empty, open, full] of scenes) {
  const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(`http://localhost:5179/tests/visual/project-harness.html${empty ? "?empty=1" : ""}`);
  await page.waitForTimeout(700);
  if (open) {
    await page.getByRole("button", { name: "Open" }).first().click();
    await page.waitForTimeout(700);
  }
  if (full) {
    // The workspace scrolls inside the app shell; capture the whole scroll area.
    const sh = await page.evaluate(() => Math.max(...[...document.querySelectorAll(".overflow-y-auto")].map((e) => e.scrollHeight)));
    await page.setViewportSize({ width: w, height: Math.min(sh + 20, 3000) });
    await page.waitForTimeout(300);
  }
  await page.screenshot({ path: `${out}/${name}.png` });
  if (errors.length) failed = true;
  console.log(name, errors.length ? `ERRORS: ${errors.join(" | ")}` : "ok");
  await page.close();
}
await browser.close();
process.exit(failed ? 1 : 0);
