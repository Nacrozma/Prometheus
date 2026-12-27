// Hand tracking through the real component in Chromium with a fake camera showing a still photo of a
// hand (MediaPipe's own Apache-2.0 test image). Needs a Vite dev server (npx vite --port 5179 &) and
// test-results/hands/{hand_landmarker.task, hand.y4m}; see docs/workshop/VERIFICATION.md.
//   node tests/visual/workshop-hands-shots.mjs <out-dir>
import fs from "node:fs";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";

const { chromium } = createRequire(import.meta.url)("playwright");
const out = process.argv[2] ?? "test-results/workshop-hands";
const model = fs.readFileSync("test-results/hands/hand_landmarker.task");
const sha = createHash("sha256").update(model).digest("hex");
if (sha !== "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1") throw new Error(`model hash ${sha}`);
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({
  args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-video-capture=${process.cwd()}/test-results/hands/hand.y4m`],
});
const page = await browser.newPage({ viewport: { width: 1000, height: 640 }, deviceScaleFactor: 1 });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => (m.type() === "error" ? errors.push(m.text()) : process.env.HANDS_DEBUG && console.log("console:", m.text())));
page.on("framenavigated", () => process.env.HANDS_DEBUG && console.log("navigated"));
await page.goto("http://localhost:5179/tests/visual/workshop-hands-harness.html");
await page.getByRole("button", { name: "Start camera" }).click();
await page.getByTestId("camera-on").waitFor({ timeout: 30000 });
const t0 = Date.now();
let detected = false;
try {
  await page.getByTestId("hand-cursor").waitFor({ timeout: 30000 });
  detected = true;
} catch {}
const latency = Date.now() - t0;
await page.waitForTimeout(800);
await page.screenshot({ path: `${out}/workshop-hand-tracking-active.png` });
await page.getByRole("button", { name: "Stop" }).click();
await page.waitForTimeout(300);
const log = await page.evaluate(() => window.__handLog);
const tracksLive = await page.evaluate(() => [...document.querySelectorAll("video")].some((v) => v.srcObject && v.srcObject.getTracks().some((t) => t.readyState === "live")));
console.log(JSON.stringify({ detected, firstDetectionMs: latency, gestureLog: log.slice(0, 5), stoppedLog: log.includes("stop"), tracksLiveAfterStop: tracksLive, errors }));
await browser.close();
process.exit(detected && !tracksLive && log.includes("stop") && !errors.length ? 0 : 1);
