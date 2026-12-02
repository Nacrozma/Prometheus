// Render this folder's prototype screens to PNG (proposal visuals only; not shipped).
// FONTS=<dir with inter/sora/jetbrains-mono fontsource folders> SCRATCH=<temp dir> node render.mjs <html> <outdir> <prefix> <screen>...
import fs from "node:fs"; import path from "node:path"; import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");
const [html, out, prefix, ...screens] = process.argv.slice(2);
const work = fs.mkdtempSync(path.join(process.env.SCRATCH, "proto-"));
fs.copyFileSync(html, path.join(work, "p.html"));
fs.mkdirSync(path.join(work, "fonts"));
const plots = path.join(path.dirname(html), "plots"); if (fs.existsSync(plots)) fs.cpSync(plots, path.join(work, "plots"), { recursive: true });
for (const [n, f] of [["inter", "inter"], ["sora", "sora"], ["jbm", "jetbrains-mono"]]) fs.copyFileSync(`${process.env.FONTS}/${f}/files/${f}-latin-wght-normal.woff2`, path.join(work, "fonts", `${n}.woff2`));
const b = await chromium.launch();
for (const s of screens) {
  const p = await b.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const errs = []; p.on("pageerror", (e) => errs.push(String(e)));
  await p.goto("file://" + path.join(work, "p.html") + "?s=" + s); await p.waitForTimeout(600);
  await p.screenshot({ path: path.join(out, `${prefix}-${s}.png`) });
  console.log(s, errs.length ? errs.join("|") : "ok"); await p.close();
}
await b.close();
