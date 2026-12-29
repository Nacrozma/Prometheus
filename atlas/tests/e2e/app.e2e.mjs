// End-to-end tests of the real desktop app (Rust core + SQLite + React UI) over WebDriver.
// Run via tests/e2e/run.sh, which builds the `e2e` binary (scripted provider, in-memory keys),
// isolates HOME and the data dir, and starts tauri-driver under a virtual display.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import { Builder, By, Key, until } from "selenium-webdriver";

const AXE = fs.readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

const APP = path.resolve(process.platform === "win32" ? "target/debug/atlas-desktop.exe" : "target/debug/atlas-desktop");
const SHOTS = process.env.ATLAS_SCREENSHOTS; // optional directory for real screenshots
let driver;
let WORKSPACE = "";
/** The workspace folder as the app itself reports it (Documents differs per OS and setup). */
async function loadWorkspace() {
  const settings = await driver.executeAsyncScript(
    "const done = arguments[arguments.length - 1]; window.__TAURI_INTERNALS__.invoke('settings_get').then(done, (e) => done(null));",
  );
  WORKSPACE = settings?.workspace_dir ?? "";
  assert.ok(WORKSPACE, "the app reports a workspace folder");
}
const workspaceDir = () => WORKSPACE;

const xpText = (tag, text) => By.xpath(`//${tag}[contains(normalize-space(.), ${JSON.stringify(text)})]`);
async function find(locator, ms = 15000) {
  return driver.wait(until.elementLocated(locator), ms);
}
async function click(text, tag = "button") {
  const el = await find(xpText(tag, text));
  await driver.wait(until.elementIsEnabled(el), 15000);
  try {
    await el.click();
  } catch (e) {
    // A transient toast can sit over the target; the element itself is enabled, so click it directly.
    if (e?.name !== "ElementClickInterceptedError") throw e;
    await driver.executeScript("arguments[0].click()", el);
  }
}
/** Wait until `text` is visible on the page (matches across text nodes, unlike an XPath text() test). */
async function waitText(text, ms = 15000) {
  try {
    await driver.wait(async () => (await driver.executeScript("return document.body.innerText")).includes(text), ms, `text "${text}"`);
  } catch (e) {
    const dir = process.env.ATLAS_FAILSHOTS ?? "test-results";
    fs.mkdirSync(dir, { recursive: true });
    const base = path.join(dir, `fail-${text.replace(/[^a-z0-9]+/gi, "_").slice(0, 40)}`);
    fs.writeFileSync(`${base}.png`, await driver.takeScreenshot(), "base64");
    fs.writeFileSync(`${base}.txt`, await driver.executeScript("return document.body.innerText"));
    throw e;
  }
}
async function shot(name) {
  if (!SHOTS) return;
  await driver.sleep(400);
  fs.mkdirSync(SHOTS, { recursive: true });
  fs.writeFileSync(path.join(SHOTS, `${name}.png`), await driver.takeScreenshot(), "base64");
}
const pageText = () => driver.executeScript("return document.body.innerText");
/**
 * True when nothing matches `selector`. Checked inside the page: asking WebDriver for elements that
 * are being removed at that moment can fail with a stale-element error (seen with the splash).
 */
const gone = (selector) => driver.executeScript(`return document.querySelector(${JSON.stringify(selector)}) === null`);
/**
 * Text of truncating spans (overflow: hidden), checked by content and real layout. WebDriver's
 * visible-text heuristic leaves such spans out even when they are drawn (seen with WebKitWebDriver),
 * so tests check the text and that it has a rendered width instead.
 */
const laidOutText = (sel) =>
  driver.executeScript(`return [...document.querySelectorAll(${JSON.stringify(sel)})].map((e) => ({ text: e.textContent.trim(), width: e.getBoundingClientRect().width }))`);
/** Navigate with the app's own keyboard shortcuts (Ctrl+1…9, Ctrl+,). */
async function go(key) {
  await driver.actions().keyDown(Key.CONTROL).sendKeys(key).keyUp(Key.CONTROL).perform();
  await driver.sleep(250);
}
/** Occurrences of `text` on the page, to wait for a new reply rather than matching an earlier one. */
async function countText(text) {
  return (await pageText()).split(text).length - 1;
}
async function waitForMore(text, before, ms = 20000) {
  await driver.wait(async () => (await countText(text)) > before, ms, `a new "${text}"`);
}
/** Atlas ignores Enter while it is responding (the composer shows Stop), so wait until it is idle. */
async function waitIdle(ms = 20000) {
  await driver.wait(
    // The Focus bar's own Stop (and Home's "Stop focus") are not a reply in progress.
    () => driver.executeScript(`return ![...document.querySelectorAll("button")].some((b) => !b.closest("[data-focus-bar]") && !b.textContent.includes("Stop focus") && b.textContent.replace(/\\s+/g, " ").includes("Stop"))`),
    ms,
    "Atlas idle",
  );
}
async function send(text) {
  await waitIdle();
  // The composer can re-render between lookup and typing; retry on a stale reference.
  for (let attempt = 0; ; attempt++) {
    try {
      const box = await find(By.id("composer"));
      await driver.wait(until.elementIsEnabled(box), 15000);
      await box.sendKeys(text, Key.ENTER);
      return;
    } catch (e) {
      if (e?.name !== "StaleElementReferenceError" || attempt >= 4) throw e;
      await driver.sleep(200);
    }
  }
}

/** The core's own command, called from the page (read-only checks). */
const invoke = (cmd, args = {}) =>
  driver.executeAsyncScript(
    "const [c, a, done] = arguments; window.__TAURI_INTERNALS__.invoke(c, a).then(done, (e) => done({ __error: e }));",
    cmd,
    args,
  );
const exactButton = (text) => By.xpath(`//button[normalize-space()=${JSON.stringify(text)}]`);
const isVisible = (sel) => driver.executeScript(`return document.querySelector(${JSON.stringify(sel)})?.style.visibility === "visible"`);
const introGone = () => gone("[data-first-launch]");
/** Exact text content (WebDriver's getText is empty while text is still fading in). */
const textOf = (sel) => driver.executeScript(`return document.querySelector(${JSON.stringify(sel)})?.textContent ?? null`);

before(async () => {
  driver = await new Builder()
    .usingServer("http://127.0.0.1:4444/")
    // On Windows, `webviewOptions` puts msedgedriver into WebView2 mode; without it msedgedriver treats the
    // app as an Edge browser binary and waits for a DevToolsActivePort file that never appears.
    .withCapabilities({
      browserName: "wry",
      "tauri:options": process.platform === "win32" ? { application: APP, webviewOptions: {} } : { application: APP },
    })
    .build();
});

after(async () => {
  await driver?.quit();
});

test("the introduction plays once on first launch, with the dedication exactly as written", async () => {
  await find(By.css("[data-first-launch='first']"), 30000);
  await driver.wait(() => isVisible("[data-dedication]"), 15000, "dedication shown");
  assert.equal(await textOf("[data-dedication]"), "Created with love.");
  // Atlas's voice ring surrounds the globe. No voice is installed yet, so it rests: no sound, no movement from audio.
  assert.equal(await (await find(By.css("[data-intro-ring]"))).getAttribute("data-intro-ring"), "idle");
  assert.equal(Number(await (await find(By.css("[data-intro-ring] [data-voice-ring]"))).getAttribute("data-level")), 0, "the ring shows no audio when none is playing");
  await shot("00-introduction-dedication");
  await driver.wait(() => isVisible("[data-welcome]"), 10000, "welcome shown");
  assert.equal(await textOf("[data-welcome]"), "Welcome. I'm Atlas. It's good to finally meet you.");
  assert.equal(await isVisible("[data-dedication]"), false, "one line at a time");
  // It ends by itself and the core records it.
  await driver.wait(introGone, 15000, "introduction ended");
  const s = await invoke("settings_get");
  assert.ok(s.first_launch.completed_at, "completion recorded by the core");
  // Reloading the window (as on the next launch) does not play the introduction again; the short
  // everyday start-up (Settings → Desktop, on by default) plays instead, without words, and ends by itself.
  // It never plays with reduced motion or in a hidden window, so check what this machine reports
  // (a Windows Server runner can report reduced motion: its animations are off by default).
  const env = await driver.executeScript(
    "return { reduced: matchMedia('(prefers-reduced-motion: reduce)').matches, visible: document.visibilityState === 'visible' }",
  );
  console.log(`# start-up environment: prefers-reduced-motion=${env.reduced} visible=${env.visible}`);
  await driver.navigate().refresh();
  if (!env.reduced && env.visible) {
    await find(By.css("[data-first-launch='everyday']"), 30000);
    assert.equal(await gone("[data-first-launch] [data-dedication]"), true, "the everyday start-up has no words");
    await driver.wait(introGone, 8000, "the everyday start-up ends by itself");
  }
  await waitText("Hello. I'm Atlas.", 30000);
  assert.equal(await gone("[data-first-launch='first']"), true, "the introduction does not repeat");
  await driver.sleep(env.reduced || !env.visible ? 3500 : 500);
  assert.ok(await introGone(), env.reduced || !env.visible ? "no start-up animation with reduced motion or a hidden window" : "nothing plays again");
});

test("first-run onboarding completes and personalises Atlas", async () => {
  await waitText("Hello. I'm Atlas.", 30000);
  // The startup splash fades out over the first screen; wait until it has been removed.
  await driver.wait(() => gone("[data-splash]"), 15000, "splash removed");
  await shot("01-welcome");
  await click("Get started");
  const name = await find(By.id("ob-name"));
  await name.sendKeys("Sam");
  await click("Continue");
  await waitText("Where your data lives");
  await shot("02-data");
  await click("Continue");
  await waitText("Connect an AI model");
  await waitText("E2E scripted provider");
  await click("Continue");
  await waitText("Choose a workspace folder");
  await click("Use Documents/Atlas Workspace");
  await waitText("Workspace:");
  await loadWorkspace();
  await click("Add a sample file (demo data)");
  await waitText("Demo file added");
  const sample = path.join(workspaceDir(), "Atlas Sample (demo data)", "household-budget-DEMO.csv");
  assert.ok(fs.existsSync(sample), "sample file must exist on disk");
  await click("Continue");
  await waitText("Meet the Atlas Map");
  await click("Continue");
  await waitText("Prometheus (optional sibling)");
  await click("Continue");
  await waitText("You're all set, Sam.");
  await shot("03-ready");
  await click("Start your first conversation");
  await waitText("Echo: Hi Atlas! I'm Sam.", 20000);
  await shot("04-first-conversation");
});

test("a read-only tool runs without approval and the result is verified", async () => {
  const before = await countText("Done. Tool result:");
  await send("calculate 6*7");
  await waitForMore("Done. Tool result:", before);
  // The reply streams word by word; wait for the full result rather than racing the stream.
  await driver.wait(async () => /"result":\s*42/.test(await pageText()), 10000, "calculator result 42 shown");
  await shot("05-tool-run");
});

test("a local write pauses for approval and runs exactly once when approved", async () => {
  const before = await countText("Done. Tool result:");
  await send("please create a note");
  await waitText("Approval needed", 20000);
  await shot("06-approval");
  await click("Approve");
  await waitForMore("Done. Tool result:", before);
  await waitIdle();
  const file = path.join(workspaceDir(), "e2e", "hello.md");
  assert.equal(fs.readFileSync(file, "utf8"), "# Hello from Atlas\n");
});

test("declining an approval performs nothing", async () => {
  const before = fs.readdirSync(path.join(workspaceDir(), "e2e"));
  await send("create a note again");
  await waitText("Approval needed", 20000);
  await click("Decline");
  await waitText("The action did not complete", 20000);
  await waitIdle();
  const after = fs.readdirSync(path.join(workspaceDir(), "e2e"));
  assert.deepEqual(after, before);
});

test("a running response can be stopped", async () => {
  await send("wait for me");
  const stop = await find(xpText("button", "Stop"));
  await driver.sleep(300);
  await stop.click();
  await waitText("Stopped by you.", 15000);
});

test("Esc stops a running reply, and a text reply can be regenerated in place", async () => {
  await send("wait for me");
  await find(xpText("button", "Stop"));
  await driver.sleep(300);
  const stopped = await countText("Stopped by you.");
  await driver.actions().sendKeys(Key.ESCAPE).perform();
  await waitForMore("Stopped by you.", stopped, 15000);
  await waitIdle();

  await driver.actions().keyDown(Key.CONTROL).sendKeys("n").keyUp(Key.CONTROL).perform();
  await driver.sleep(300);
  await send("regenerate me");
  await waitText("Echo: regenerate me", 20000);
  await waitIdle();
  const conv = (await invoke("conversations_list", { projectId: null, includeArchived: false, limit: 1, offset: 0 }))[0];
  const before = (await invoke("conversation_messages", { id: conv.id })).filter((m) => m.role !== "notice");
  assert.deepEqual(before.map((m) => m.role), ["user", "assistant"]);
  // The action row appears on hover; click it directly.
  await driver.executeScript("arguments[0].click()", await find(exactButton("Regenerate")));
  await driver.wait(async () => {
    const now = (await invoke("conversation_messages", { id: conv.id })).filter((m) => m.role !== "notice");
    return now.length === 2 && now[1].role === "assistant" && now[1].id !== before[1].id;
  }, 20000, "reply replaced");
  const after = (await invoke("conversation_messages", { id: conv.id })).filter((m) => m.role !== "notice");
  assert.equal(after[0].id, before[0].id, "the question is kept, not duplicated");
  await waitIdle();
  assert.equal(await countText("Echo: regenerate me"), 1, "one reply on screen");
});

test("Mission Control shows the real execution history", async () => {
  await go("5");
  await waitText("Execution timeline");
  await driver.sleep(300);
  const body = await pageText();
  assert.match(body, /files\.create|calc\.evaluate/);
  assert.match(body, /Completed/);
  await shot("07-mission-control");
});

test("the Atlas Map renders nodes from live state", async () => {
  await go("3");
  await waitText("ATLAS CORE", 20000);
  await waitText("Calculator");
  await waitText("E2E scripted provider");
  await shot("08-atlas-map");
  await click("Calculator", "p");
  await waitText("Connections");
  await shot("09-map-inspector");
});

test("memory can be added, found and deleted", async () => {
  await go("7");
  await click("Add memory");
  const box = await find(By.id("mem-c"));
  await box.sendKeys("Prefers metric units for measurements");
  await click("Save");
  await waitText("Prefers metric units for measurements");
  await shot("10-memory");
  await driver.findElement(By.css('[aria-label="Delete memory: Prefers metric units for measurements"]')).click();
  await click("Delete", "button[ancestor::*[@role='dialog']]");
  await driver.wait(async () => !(await pageText()).includes("Prefers metric units"), 10000);
});

test("integrations show honest states and settings persist", async () => {
  await go("9");
  await waitText("Web search (Tavily)");
  await waitText("Planned — not available in this version");
  await shot("11-integrations");
  await go(",");
  await click("Permissions");
  await waitText("Always denied");
  await shot("12-settings-permissions");
  await click("Appearance");
  await click("Daylight");
  await driver.wait(async () => (await driver.executeScript("return document.documentElement.dataset.theme")) === "light", 5000);
  await click("Companion", "button");
  await shot("13-settings-light");
  await click("Appearance");
  await click("Deep Orbit");
});

test("personality presets apply their settings, and the introduction replays as a still scene under reduced motion", async () => {
  await go(",");
  await click("Companion", "button");
  await driver.findElement(By.xpath("//button[@role='radio'][.//span[normalize-space()='Concise']]")).click();
  await driver.wait(async () => (await invoke("settings_get")).companion.personality === "concise", 5000, "preset saved");
  const c = (await invoke("settings_get")).companion;
  assert.deepEqual([c.tone, c.verbosity, c.proactivity], ["precise", "concise", "reserved"]);
  await driver.findElement(By.xpath("//button[@role='radio'][.//span[normalize-space()='Professional']]")).click();
  await driver.wait(async () => (await invoke("settings_get")).companion.personality === "professional", 5000);
  await shot("13b-personality-presets");

  await click("Appearance");
  await driver.findElement(exactButton("Reduced")).click();
  await driver.wait(async () => (await driver.executeScript("return document.documentElement.dataset.motion")) === "reduced", 5000);
  await driver.findElement(exactButton("About")).click();
  await click("Replay");
  const intro = await find(By.css("[data-first-launch='replay']"));
  assert.equal(await intro.getAttribute("data-reduced"), "true");
  await driver.wait(() => isVisible("[data-dedication]"), 5000, "dedication shown");
  assert.equal(await textOf("[data-dedication]"), "Created with love.");
  await shot("14-introduction-replay-reduced");
  await driver.actions().sendKeys(Key.ESCAPE).perform();
  await driver.wait(introGone, 5000, "skipped with Esc");
  await click("Appearance");
  await driver.findElement(exactButton("System")).click();
});

/** Voice checks read what the app measured from real Web Audio (stand-in engines; see VoiceProvider). */
const voice = (expr) => driver.executeScript(`return window.__atlasVoice ? window.__atlasVoice.${expr} : null`);
const composerValue = () => driver.executeScript("return document.getElementById('composer')?.value ?? ''");
function wavFiles(dir) {
  const out = [];
  const walk = (d) => {
    for (const e of fs.existsSync(d) ? fs.readdirSync(d, { withFileTypes: true }) : []) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) walk(p);
      else if (/\.(wav|pcm|webm|ogg)$/i.test(e.name)) out.push(p);
    }
  };
  walk(dir);
  return out;
}

test("voice: verified downloads, push-to-talk into an editable message, a spoken reply through real playback, and Esc stops it", async () => {
  await go(",");
  await (await find(exactButton("Voice"))).click();
  await find(By.css("[data-voice-settings]"));
  await (await find(By.css('[data-voice-settings] [role=switch][aria-label="Voice"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).voice.enabled === true, 5000, "voice enabled");
  await waitText("Test build: stand-in engines, not real speech");

  // A download whose checksum does not match is refused and nothing is installed.
  await (await find(By.css('[data-artifact="voice-en_US-ryan-medium"] [data-action="download"]'))).click();
  await waitText("failed its integrity check", 20000);
  assert.equal(await (await find(By.css('[data-artifact="voice-en_US-ryan-medium"]'))).getAttribute("data-state"), "not_installed");

  // Speech output and recognition set up through the real download, checksum and unpack path.
  await click("Set up speech output");
  await find(By.css('[data-artifact="voice-en_GB-alba-medium"][data-state="installed"]'), 30000);
  assert.deepEqual(await invoke("voice_verify", { id: "voice-en_GB-alba-medium" }), []);
  await click("Set up speech recognition");
  await find(By.css('[data-artifact="stt-whisper-base"][data-state="installed"]'), 30000);
  await (await find(By.css('[role=switch][aria-label="Read replies aloud"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).voice.speak_responses === true, 5000);
  await shot("15-voice-settings");

  // Voice check (stand-in engines here, so this proves the flow and the capture path, not hardware).
  await click("Play test sentence");
  await find(By.css("[data-speaker-question]"), 20000);
  await click("Clearly");
  await find(By.css('[data-check-results] [data-result="speaker"]'));
  await driver.actions().sendKeys(Key.ESCAPE).perform(); // stop the test sentence
  await driver.executeScript("arguments[0].click()", await find(By.xpath("//*[@data-voice-check]//button[normalize-space(.)='Start']")));
  await find(By.xpath("//*[@data-voice-check]//button[normalize-space(.)='Stop']"));
  await driver.sleep(1000);
  await driver.executeScript("arguments[0].click()", await find(By.xpath("//*[@data-voice-check]//button[normalize-space(.)='Stop']")));
  await find(By.css('[data-check-results] [data-result="microphone"]'), 15000);
  await waitText("Heard: “What is 6 times 7?”");
  // The maintained capture API (an audio worklet) is what actually ran in this web view.
  assert.equal(await voice("backend()"), "worklet", "microphone capture uses the audio worklet");
  assert.equal(await voice("capturing()"), false);
  await driver.executeScript("document.querySelector('[data-voice-check]').scrollIntoView({ block: 'center' })");
  await driver.wait(async () => (await driver.executeScript("return document.querySelectorAll('[data-sonner-toast]').length")) === 0, 8000).catch(() => {});
  await shot("15b-voice-check");

  // Push-to-talk: the stand-in microphone is a test tone; the ring measures it.
  await driver.actions().keyDown(Key.CONTROL).sendKeys("n").keyUp(Key.CONTROL).perform();
  await driver.sleep(400);
  await driver.executeScript("arguments[0].click()", await find(By.css("[data-mic]"))); // toasts can cover the composer
  await find(By.css('[data-mic][data-capture="listening"]'));
  await waitText("Microphone on");
  await find(By.css('[data-voice-bar] [data-voice-ring][data-state="listening"]'));
  // The analyser window is ~12 ms, so sample until the signal shows (speech has gaps between syllables).
  await driver.wait(async () => (await voice("level()")) > 0.01, 3000, "the ring reads real microphone-path audio");
  await driver.sleep(1000); // speak for a moment (recordings under 0.3 s are refused as too short)
  await driver.executeScript("arguments[0].click()", await find(By.css("[data-mic]"))); // toasts can cover the composer
  await driver.wait(async () => (await composerValue()) === "What is 6 times 7?", 10000, "transcript in the composer for review");
  assert.equal(await voice("capturing()"), false, "the microphone is released");

  // The transcript is edited, then sent through the normal pipeline; the reply is spoken.
  const box = await find(By.id("composer"));
  await box.sendKeys(" Thanks.", Key.ENTER);
  await waitText("Echo: What is 6 times 7? Thanks.", 20000);
  await driver.wait(async () => (await voice("playback()")) === "speaking", 15000, "speaking");
  await find(By.css('[data-voice-bar] [data-voice-ring][data-state="speaking"]'));
  await driver.wait(async () => (await voice("level()")) > 0.01, 3000, "the ring reads the real playback signal");
  await find(By.css("[data-voice-caption]"));
  await shot("16-voice-speaking");

  // Esc interrupts at once; the reply text stays exactly as written and nothing is re-sent.
  const conv = (await invoke("conversations_list", { projectId: null, includeArchived: false, limit: 1, offset: 0 }))[0];
  const before = (await invoke("conversation_messages", { id: conv.id })).length;
  await driver.actions().sendKeys(Key.ESCAPE).perform();
  await driver.wait(async () => (await voice("playback()")) === "idle", 2000, "speech stopped promptly");
  await driver.sleep(300);
  assert.equal(await voice("level()"), 0, "silence after the stop");
  assert.equal(await countText("Echo: What is 6 times 7? Thanks."), 1, "the reply text is intact");
  assert.equal((await invoke("conversation_messages", { id: conv.id })).length, before, "no new request after the interruption");
});

test("voice: settings persist, offline speech still works but downloads are refused, microphone loss is handled, reduced motion stills the ring, and no audio is stored", async () => {
  await driver.navigate().refresh();
  await find(By.css("nav"), 30000);
  await driver.wait(() => gone("[data-splash]"), 15000, "splash removed after the reload");
  await driver.wait(introGone, 8000, "the everyday start-up ended");
  const s = await invoke("settings_get");
  assert.equal(s.voice.enabled, true);
  assert.equal(s.voice.speak_responses, true);
  const st = await invoke("voice_status");
  assert.ok(st.tts_ready && st.stt_ready);
  assert.equal(st.voices.find((v) => v.id === "voice-en_GB-alba-medium").state, "installed");

  // Offline mode: local speech keeps working; downloads are refused with a clear reason.
  await invoke("settings_update", { settings: { ...s, network: { ...s.network, offline_mode: true } } });
  await go("2");
  // After a reload no conversation is open; open the one from the previous test.
  await click("What is 6 times 7? Thanks.");
  await waitText("Echo: What is 6 times 7? Thanks.", 15000);
  await driver.executeScript("arguments[0].click()", await find(exactButton("Speak")));
  await driver.wait(async () => (await voice("playback()")) === "speaking", 15000, "speaks offline");
  await driver.executeScript("arguments[0].click()", await find(By.css('[aria-label="Stop speaking (Esc)"]')));
  await driver.wait(async () => (await voice("playback()")) === "idle", 2000);
  await go(",");
  await (await find(exactButton("Voice"))).click();
  await (await find(By.css('[data-artifact="stt-whisper-tiny"] [data-action="download"]'))).click();
  await waitText("offline mode is on", 10000);
  const s2 = await invoke("settings_get");
  await invoke("settings_update", { settings: { ...s2, network: { ...s2.network, offline_mode: false } } });

  // The microphone disappears mid-recording: listening stops with a clear message; typing still works.
  await go("2");
  await driver.executeScript("arguments[0].click()", await find(By.css("[data-mic]"))); // toasts can cover the composer
  await find(By.css('[data-mic][data-capture="listening"]'));
  await driver.executeScript("window.__atlasVoice.micLost('The microphone was disconnected.')");
  await waitText("The microphone was disconnected.");
  assert.equal(await voice("capturing()"), false);
  const echoes = await countText("Echo: typed after the microphone left");
  await send("typed after the microphone left");
  await waitForMore("Echo: typed after the microphone left", echoes);
  await driver.actions().sendKeys(Key.ESCAPE).perform(); // stop the spoken reply

  // Reduced motion: the ring is still (no animation frames while idle).
  await go(",");
  await click("Appearance");
  await (await find(exactButton("Reduced"))).click();
  await driver.executeScript("arguments[0].click()", await find(By.css('nav[aria-label="Main"] button[aria-label="Voice"]')));
  const ring = await find(By.css("[data-voice-ring]"));
  await driver.wait(async () => (await ring.getAttribute("data-reduced")) === "true", 5000);
  // A still frame is drawn on each state change; let pending changes settle, then expect none.
  let f1 = await ring.getAttribute("data-frames");
  await driver.wait(async () => {
    await driver.sleep(800);
    const f = await ring.getAttribute("data-frames");
    if (f === f1) return true;
    f1 = f;
    return false;
  }, 8000);
  await driver.sleep(1500);
  assert.equal(await ring.getAttribute("data-frames"), f1, "no animation loop under reduced motion");
  await shot("17-voice-page-reduced");
  await go(",");
  await click("Appearance");
  await (await find(exactButton("System"))).click();

  // The guided setup walks through speakers and microphone (everything is already downloaded here).
  await go(",");
  await (await find(exactButton("Voice"))).click();
  await driver.executeScript("arguments[0].click()", await find(By.css("[data-open-wizard]")));
  await find(By.css('[data-audio-wizard][data-step="Welcome"]'));
  await click("Continue");
  await find(By.css('[data-audio-wizard][data-step="Speakers"]'));
  await click("Play a test sentence");
  await driver.wait(async () => (await voice("playback()")) === "speaking", 15000, "the test sentence plays");
  await click("Yes");
  await shot("17b-audio-wizard-speakers");
  await click("Continue");
  await find(By.css('[data-audio-wizard][data-step="Microphone"]'));
  assert.equal(await voice("playback()"), "speaking", "moving on does not cut the sentence off");
  await driver.actions().sendKeys(Key.ESCAPE).perform(); // Esc stops speech first, not the dialog
  await driver.wait(async () => (await voice("playback()")) === "idle", 3000);
  await find(By.css("[data-audio-wizard]"));
  await click("Test the microphone");
  await find(By.css('[data-mic-result="heard"]'), 10000);
  await shot("17b2-audio-wizard-microphone");
  assert.equal(await voice("capturing()"), false, "the microphone is released after the test");
  await click("Continue");
  await find(By.css('[data-audio-wizard][data-step="Done"]'));
  await waitText("Speaking: ready");
  await waitText("Listening: ready");
  await shot("17b3-audio-wizard-done");
  await click("Finish");
  await driver.wait(() => gone("[data-audio-wizard]"), 5000);

  // With a voice ready, Atlas speaks its welcome in the introduction and the ring shows that real sound.
  await (await find(exactButton("About"))).click();
  await click("Replay");
  await find(By.css("[data-first-launch='replay']"));
  assert.equal(await (await find(By.css("[data-intro-ring]"))).getAttribute("data-intro-ring"), "idle", "silent until Atlas actually speaks");
  await find(By.css('[data-intro-ring="speaking"]'), 30000);
  await driver.wait(async () => (await voice("level()")) > 0.01, 3000, "the introduction's ring reads the real playback signal");
  await shot("17c-introduction-speaking");
  await driver.actions().sendKeys(Key.ESCAPE).perform();
  await driver.wait(introGone, 5000, "skipped with Esc");
  await driver.wait(async () => (await voice("playback()")) === "idle", 3000, "skipping the introduction stops its speech");

  // Nothing recorded or synthesised was left on disk.
  assert.equal((await invoke("voice_status")).temp_audio_files, 0);
  if (process.env.ATLAS_DATA_DIR) assert.deepEqual(wavFiles(process.env.ATLAS_DATA_DIR), [], "no audio files in Atlas's data folder");
});

test("tasks: plain-language entry, day views, overdue, steps and history, completion, a task added from a conversation, and deletion that asks first", async () => {
  const navTasks = async () => (await find(By.css('nav[aria-label="Main"] button[aria-label="Tasks"]'))).click();
  const row = (title) => By.css(`[data-task=${JSON.stringify(title)}]`);
  await navTasks();
  await find(By.css("[data-tasks-page]"));
  await waitText("Nothing due today");

  // A plain-language line is shown as it will be understood, then saved.
  const entry = await find(By.css('input[aria-label="New task"]'));
  await entry.sendKeys("Call the dentist tomorrow 9am !high #health");
  await find(By.css("[data-quick-preview]"));
  await waitText("Tomorrow 09:00");
  await shot("18-tasks-quick-entry");
  await entry.sendKeys(Key.ENTER);
  const dentist = await find(row("Call the dentist"));
  assert.equal(await dentist.getAttribute("data-overdue"), "false");
  await find(By.css('[data-task-group="Tomorrow"]'));
  const saved = (await invoke("todos_list", { filter: { view: "open" } })).find((t) => t.title === "Call the dentist");
  assert.equal(saved.due_time, "09:00");
  assert.equal(saved.priority, "high");
  assert.equal(saved.category, "health");
  assert.ok(saved.remind_at, "a timed task gets a reminder");

  // An undated task, a weekly one, and one that was due last week.
  await (await find(By.css('input[aria-label="New task"]'))).sendKeys("Buy milk", Key.ENTER);
  await find(row("Buy milk"));
  await (await find(By.css('input[aria-label="New task"]'))).sendKeys("Water the plants every week", Key.ENTER);
  const lastWeek = new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10);
  await invoke("todo_create", { task: { title: "Renew the car insurance", due_date: lastWeek, priority: "urgent" } });
  await (await find(exactButton("Today"))).click();
  const late = await find(row("Renew the car insurance"));
  assert.equal(await late.getAttribute("data-overdue"), "true");
  await find(By.css('[data-task-group="Overdue"]'));
  await waitText("1 overdue");
  await shot("18b-tasks-today");

  // Steps and history live inside the task.
  await driver.executeScript("arguments[0].click()", await find(By.css('[data-task="Renew the car insurance"] [data-open]')));
  await find(By.css("[data-task-dialog]"));
  // No time was given, so no time is shown (only a way to add one).
  await find(By.css("[data-add-time]"));
  assert.equal(await gone('input[aria-label="Due time"]'), true);
  await (await find(By.css('input[aria-label="New step"]'))).sendKeys("Compare three quotes", Key.ENTER);
  await find(By.css('[data-task-dialog] [data-task="Compare three quotes"]'));
  await (await find(By.css('input[aria-label="New step"]'))).sendKeys("Call the broker", Key.ENTER);
  await find(By.css('[data-task-dialog] [data-task="Call the broker"]'));
  await driver.executeScript("arguments[0].click()", await find(By.css('[data-task-dialog] button[aria-label="Complete Compare three quotes"]')));
  await driver.wait(async () => (await invoke("todos_list", { filter: { view: "open", search: "insurance" } }))[0]?.subtasks_done === 1, 5000);
  await shot("18c-task-details");
  await driver.executeScript("arguments[0].click()", await find(By.xpath("//div[@role='dialog']//button[normalize-space()='Done']")));
  await driver.wait(() => gone("[data-task-dialog]"), 5000);
  await waitText("1 of 2 steps");

  // Completing a repeating task brings its next occurrence; the finished one is kept under Done.
  await (await find(exactButton("All open"))).click();
  await driver.executeScript("arguments[0].click()", await find(By.css('button[aria-label="Complete Water the plants"]')));
  await driver.wait(async () => (await invoke("todos_list", { filter: { view: "done" } })).some((t) => t.title === "Water the plants"), 5000);
  const plants = (await invoke("todos_list", { filter: { view: "open", search: "plants" } }));
  assert.equal(plants.length, 1, "exactly one next occurrence");
  assert.equal(plants[0].recurrence, "weekly");
  assert.ok(plants[0].due_date > new Date().toISOString().slice(0, 10) || plants[0].due_date >= lastWeek);

  // Asking in a conversation adds a real task, without an approval prompt.
  await go("2");
  await driver.actions().keyDown(Key.CONTROL).sendKeys("n").keyUp(Key.CONTROL).perform();
  await driver.sleep(400);
  await send("Remind me to book the flights tomorrow at 8am");
  await waitText("Done. Tool result:", 20000);
  assert.equal((await invoke("approvals_pending")).length, 0, "adding a task does not ask");
  const flights = (await invoke("todos_list", { filter: { view: "open", search: "flights" } }))[0];
  assert.equal(flights.title, "book the flights");
  assert.equal(flights.source, "atlas");
  assert.equal(flights.due_time, "08:00");
  await navTasks();
  await (await find(exactButton("This week"))).click();
  await find(row("book the flights"));
  await waitText("added by Atlas");
  await shot("18d-task-from-conversation");

  // Deleting asks first; Cancel keeps the task.
  await driver.executeScript("arguments[0].click()", await find(By.css('button[aria-label="Delete book the flights"]')));
  await waitText("Delete this task?");
  await click("Cancel");
  await driver.sleep(300);
  assert.equal((await invoke("todos_list", { filter: { view: "open", search: "flights" } })).length, 1);
  await driver.executeScript("arguments[0].click()", await find(By.css('button[aria-label="Delete book the flights"]')));
  await waitText("Delete this task?");
  await driver.executeScript("arguments[0].click()", await find(By.xpath("//div[@role='dialog']//button[normalize-space()='Delete']")));
  await driver.wait(async () => (await invoke("todos_list", { filter: { view: "open", search: "flights" } })).length === 0, 5000);

  // The core refuses what the page would never send.
  assert.ok((await invoke("todo_create", { task: { title: "   " } })).__error);
  assert.ok((await invoke("todo_create", { task: { title: "x", due_date: "2026-02-31" } })).__error);
  assert.ok((await invoke("todo_set_status", { id: saved.id, status: "sideways" })).__error);
  assert.ok((await invoke("todo_postpone", { id: saved.id, days: 100000 })).__error);
});

test("scheduler: a reminder arrives on time with Done and Snooze, a missed one is reported once, and the global pause holds", async () => {
  const soon = (sec) => new Date(Date.now() + sec * 1000).toISOString();
  const jobs = async () => (await invoke("schedule_jobs", { limit: 100 })).jobs;
  const toastOf = (title) => By.xpath(`//li[@data-sonner-toast][.//*[contains(normalize-space(.), ${JSON.stringify(title)})]]`);
  await (await find(By.css('nav[aria-label="Main"] button[aria-label="Tasks"]'))).click();

  // A reminder a few seconds away: delivered at its time, shown in Atlas with Done and Snooze.
  const t = await invoke("todo_create", { task: { title: "Stretch and drink water", remind_at: soon(4) } });
  assert.ok(t.id, JSON.stringify(t));
  const toast = await find(toastOf("Stretch and drink water"), 30000);
  await shot("19-reminder-toast");
  const delivered = (await jobs()).find((j) => j.subject === t.id);
  assert.equal(delivered.status, "done");
  assert.equal(delivered.kind, "reminder");
  await driver.executeScript("arguments[0].click()", await toast.findElement(By.xpath(".//button[normalize-space()='Snooze 10 min']")));
  await driver.wait(async () => {
    const r = (await invoke("todo_detail", { id: t.id })).task.remind_at;
    return r && Date.parse(r) - Date.now() > 8 * 60 * 1000;
  }, 5000, "snoozed ten minutes");
  await driver.wait(async () => (await jobs()).some((j) => j.subject === t.id && j.status === "pending"), 10000, "the snoozed reminder is scheduled again");

  // A reminder set for three days ago was never "missed": no job, no notice, no noise.
  // (Reminders that fall due while Atlas is closed are grouped into one notice: covered by the core tests.)
  const old = await invoke("todo_create", { task: { title: "Return the library books", remind_at: new Date(Date.now() - 3 * 86400000).toISOString() } });
  await driver.sleep(5000);
  assert.equal((await jobs()).some((j) => j.subject === old.id), false, "nothing scheduled for a moment long past");
  const notices = (await invoke("notifications_list", { limit: 20 })).items;
  assert.equal(notices.some((n) => n.detail.startsWith("Return the library books") || n.title.includes("missed")), false);

  // The global pause holds a due reminder; resuming delivers it (it is within the grace period).
  await go(",");
  await (await find(exactButton("Reminders & schedule"))).click();
  await find(By.css("[data-schedule-settings]"));
  await (await find(By.css('[role=switch][aria-label="Pause proactive activity"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).schedule.paused === true, 5000);
  const held = await invoke("todo_create", { task: { title: "Held while paused", remind_at: soon(2) } });
  await driver.sleep(6000);
  assert.equal((await jobs()).find((j) => j.subject === held.id)?.status, "pending", "nothing runs while paused");
  await waitText("Paused");
  await shot("19b-schedule-settings-paused");
  await (await find(By.css('[role=switch][aria-label="Pause proactive activity"]'))).click();
  await driver.wait(async () => (await jobs()).find((j) => j.subject === held.id)?.status === "done", 15000, "delivered after resuming");
  await find(By.css('[data-job="reminder"][data-job-status="done"]'));
  await find(By.css('[data-job="reminder"][data-job-status="pending"]'));
  await shot("19c-schedule-history");
  const audit = await invoke("recent_errors", { limit: 50 });
  assert.ok(Array.isArray(audit));

  // The core refuses bad schedule settings.
  const s = await invoke("settings_get");
  assert.ok((await invoke("settings_update", { settings: { ...s, schedule: { ...s.schedule, deadline_hour: 30 } } })).__error);
  assert.ok((await invoke("todo_snooze", { id: t.id, minutes: 0 })).__error);

  // Tidy up so later tests start quiet.
  for (const x of [t, old, held]) await invoke("todo_delete", { id: x.id });
  await invoke("notifications_clear");
  await driver.wait(() => gone("[data-sonner-toast]"), 40000).catch(() => {});
});

test("Command Center: today's briefing and priorities come from real tasks, ticking one completes it, Home can be customized, and the daily briefing arrives on time", async () => {
  const ymd = (offset) => {
    const d = new Date(Date.now() + offset * 86400000);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  };
  // Start from an empty list (earlier tests leave tasks behind; this data folder is a throwaway).
  for (const t of await invoke("todos_list", { filter: { view: "open" } })) await invoke("todo_delete", { id: t.id });
  const made = [];
  for (const task of [
    { title: "Send the invoice to Marta", due_date: ymd(-2), priority: "high" },
    { title: "Water the plants", due_date: ymd(0) },
    { title: "Call the dentist", due_date: ymd(0), priority: "urgent" },
    { title: "Renew the passport", due_date: ymd(3) },
  ]) {
    const t = await invoke("todo_create", { task });
    assert.ok(t.id, JSON.stringify(t));
    made.push(t);
  }
  const finished = await invoke("todo_create", { task: { title: "Back up the laptop" } });
  await invoke("todo_set_status", { id: finished.id, status: "done" });
  made.push(finished);

  // The core's view, which the page shows as it is.
  const cc = await invoke("command_center");
  assert.equal(cc.briefing.overdue.length, 1);
  assert.equal(cc.briefing.today.length, 2);
  assert.ok(cc.briefing.upcoming.some((t) => t.title === "Renew the passport"));
  assert.ok(cc.briefing_text.startsWith("2 tasks are due today"), cc.briefing_text);
  assert.ok(cc.briefing_text.includes("No calendar is connected"), "says what it cannot see");

  await go("1");
  await find(By.css("[data-command-center]"));
  await waitText("2 tasks are due today");
  await find(By.css('[data-priorities] [data-cc-task="Send the invoice to Marta"]'));
  await find(By.css('[data-priorities] [data-cc-task="Call the dentist"]'));
  await find(By.css('[data-coming-up] [data-cc-task="Renew the passport"]'));
  await find(By.css("[data-accomplished]"));
  await waitText("Back up the laptop");
  await shot("20-command-center");

  // Ticking a priority completes the real task and the briefing updates.
  await driver.executeScript("arguments[0].click()", await find(By.css('button[aria-label="Complete Water the plants"]')));
  await driver.wait(async () => (await invoke("todo_detail", { id: made[1].id })).task.status === "done", 5000, "the task is done");
  await waitText("Due today: Call the dentist.");

  // Customize: hiding the briefing is saved in settings and removes it from Home.
  await click("Customize");
  await find(By.css("[data-customize-home]"));
  await shot("20b-customize-home");
  await (await find(By.css('[data-customize-home] [role=switch][aria-label="Today\'s briefing"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).home.show_briefing === false, 5000);
  await click("Done");
  await driver.wait(() => gone("[data-briefing]"), 5000);
  const s1 = await invoke("settings_get");
  await invoke("settings_update", { settings: { ...s1, home: { ...s1.home, show_briefing: true } } });
  await find(By.css("[data-briefing]"));

  // The daily briefing: off by default; on, at a time a minute away, it is scheduled and delivered.
  assert.equal(s1.briefing.enabled, false, "off until the owner turns it on");
  await go(",");
  await (await find(exactButton("Reminders & schedule"))).click();
  await find(By.css("[data-briefing-settings]"));
  await (await find(By.css('[data-briefing-settings] [role=switch][aria-label="Daily briefing"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).briefing.enabled === true, 5000);
  await shot("20c-briefing-settings");
  const next = new Date(Date.now() + 65000);
  const hhmm = `${String(next.getHours()).padStart(2, "0")}:${String(next.getMinutes()).padStart(2, "0")}`;
  const s2 = await invoke("settings_get");
  await invoke("settings_update", { settings: { ...s2, briefing: { ...s2.briefing, time: hhmm } } });
  const jobs = async () => (await invoke("schedule_jobs", { limit: 100 })).jobs;
  await driver.wait(async () => (await jobs()).some((j) => j.kind === "briefing" && j.status === "pending"), 40000, "the briefing is scheduled");
  await driver.wait(async () => (await jobs()).some((j) => j.kind === "briefing" && j.status === "done"), 150000, "the briefing is delivered at its time");
  const notes = (await invoke("notifications_list", { limit: 20 })).items;
  const brief = notes.find((n) => n.category === "briefing");
  assert.ok(brief, JSON.stringify(notes.map((n) => [n.category, n.title])));
  assert.ok(brief.detail.includes("Call the dentist"), brief.detail);

  // The core refuses a briefing time that is not a time.
  assert.ok((await invoke("settings_update", { settings: { ...s2, briefing: { ...s2.briefing, time: "25:99" } } })).__error);

  // Tidy up so later tests start quiet.
  const s3 = await invoke("settings_get");
  await invoke("settings_update", { settings: { ...s3, briefing: { ...s3.briefing, enabled: false } } });
  for (const t of made) await invoke("todo_delete", { id: t.id });
  await invoke("notifications_clear");
  await driver.wait(() => gone("[data-sonner-toast]"), 40000).catch(() => {});
});

test("Focus Mode holds what can wait and lets approvals through, ends with a summary, and the recap shows what happened while away", async () => {
  const soon = (sec) => new Date(Date.now() + sec * 1000).toISOString();
  const toastOf = (title) => By.xpath(`//li[@data-sonner-toast][.//*[contains(normalize-space(.), ${JSON.stringify(title)})]]`);
  await invoke("notifications_clear");

  // Start from Tasks: a task's Focus button opens the dialog with that task chosen.
  const d0 = new Date();
  const today = `${d0.getFullYear()}-${String(d0.getMonth() + 1).padStart(2, "0")}-${String(d0.getDate()).padStart(2, "0")}`;
  const essay = await invoke("todo_create", { task: { title: "Outline the essay", due_date: today } });
  await (await find(By.css('nav[aria-label="Main"] button[aria-label="Tasks"]'))).click();
  // The row's buttons appear on hover or keyboard focus; click it directly.
  await driver.executeScript("arguments[0].click()", await find(By.css('button[aria-label="Focus on Outline the essay"]')));
  await find(By.css("[data-focus-dialog]"));
  await driver.wait(async () => (await (await find(By.css('select[aria-label="Task to focus on"]'))).getAttribute("value")) === essay.id, 5000, "the task is preselected");
  for (const preset of ["15 min", "25 min", "50 min", "90 min"]) await find(exactButton(preset));
  await (await find(By.css('input[aria-label="Other length in minutes"]'))).sendKeys("40");
  await click("Start focusing");
  await find(By.css("[data-focus-bar]"));
  const onTask = (await invoke("focus_status")).active;
  assert.equal(onTask.todo_title, "Outline the essay");
  assert.equal(Math.round((Date.parse(onTask.planned_end) - Date.parse(onTask.started_at)) / 60000), 40, "custom length");
  // What the bar shows, and that it is really laid out (not squeezed to nothing).
  const what = await driver.executeScript(`const e = document.querySelector("[data-focus-what]"); const r = e?.getBoundingClientRect(); const b = document.querySelector("[data-focus-bar]").getBoundingClientRect(); return { text: e?.textContent, width: r?.width ?? 0, bar: b.width, win: window.innerWidth, html: document.querySelector("[data-focus-bar]").outerHTML.slice(0, 600) }`);
  assert.equal(what.text, "Outline the essay", JSON.stringify(what));
  assert.ok(what.width > 40, `title laid out: ${JSON.stringify(what)}`);
  await invoke("focus_stop");
  await driver.wait(() => gone("[data-focus-bar]"), 5000);
  await invoke("notifications_clear");

  // Start from Home: 15 minutes, with a label.
  await go("1");
  await click("Focus");
  await find(By.css("[data-focus-dialog]"));
  await (await find(exactButton("15 min"))).click();
  await (await find(By.css('input[aria-label="Focus label"]'))).sendKeys("Draft the essay");
  await shot("21-focus-start");
  await click("Start focusing");
  await find(By.css("[data-focus-bar]"));
  await driver.wait(async () => (await driver.executeScript(`return document.querySelector("[data-focus-what]")?.textContent`)) === "Draft the essay", 5000, "the label is shown");
  const st = await invoke("focus_status");
  assert.equal(st.active.label, "Draft the essay");
  assert.equal(Math.round((Date.parse(st.active.planned_end) - Date.parse(st.active.started_at)) / 60000), 15);

  // A second session and impossible lengths are refused by the core.
  assert.ok((await invoke("focus_start", { minutes: 25 })).__error, "only one session at a time");
  await invoke("focus_stop");
  assert.ok((await invoke("focus_start", { minutes: 2 })).__error);
  assert.ok((await invoke("focus_start", { minutes: 600 })).__error);
  await invoke("focus_start", { minutes: 15, label: "Draft the essay" });
  await find(By.css("[data-focus-bar]"));

  // A reminder falls due during the session: listed (held), but no toast.
  const t = await invoke("todo_create", { task: { title: "Stretch break", remind_at: soon(3) } });
  await driver.wait(async () => (await invoke("notifications_list", { limit: 20 })).items.some((n) => n.detail.includes("Stretch break")), 30000, "the reminder was raised");
  const held = (await invoke("notifications_list", { limit: 20 })).items.find((n) => n.detail.includes("Stretch break"));
  assert.equal(held.held, true, "held while focusing");
  assert.equal(held.shown_by_system, false);
  await driver.sleep(1500);
  assert.equal((await driver.findElements(toastOf("Stretch break"))).length, 0, "no toast while focusing");
  // An approval during the session still comes through: listed unheld (and shown, when allowed).
  await go("2");
  await send("create a note during focus");
  await waitText("Approval needed", 20000);
  await driver.wait(async () => (await invoke("notifications_list", { limit: 20 })).items.some((n) => n.category === "approval"), 10000, "approval raised");
  const appr = (await invoke("notifications_list", { limit: 20 })).items.find((n) => n.category === "approval");
  assert.equal(appr.held, false, "approvals are never held");
  await click("Decline");
  await waitText("The action did not complete", 20000);
  await go("1");
  await waitText("Stop focus");
  // The countdown is coherent with the session the core reports.
  const left = await (await find(By.css("[data-focus-left]"))).getText();
  const [mm, ss] = left.split(":").map(Number);
  const coreLeft = (Date.parse((await invoke("focus_status")).active.planned_end) - Date.now()) / 1000;
  assert.ok(Math.abs(mm * 60 + ss - coreLeft) < 5, `countdown ${left} vs ${Math.round(coreLeft)}s left`);
  await shot("21b-focus-running");

  // Stopping releases what waited and says so: exactly what was held, nothing else.
  const heldBefore = (await invoke("notifications_list", { limit: 50 })).items.filter((n) => n.held);
  assert.ok(heldBefore.some((n) => n.detail.includes("Stretch break")) && heldBefore.every((n) => n.category !== "approval"), JSON.stringify(heldBefore));
  // Found again: the bar re-renders as pages change, so an earlier reference can be stale.
  await (await find(By.xpath("//*[@data-focus-bar]//button[normalize-space()='Stop']"))).click();
  await driver.wait(() => gone("[data-focus-bar]"), 5000);
  await driver.wait(async () => (await invoke("notifications_list", { limit: 20 })).items.some((n) => n.category === "focus"), 5000);
  const items = (await invoke("notifications_list", { limit: 20 })).items;
  const summary = items.find((n) => n.category === "focus");
  assert.match(summary.title, /^Focus session stopped: Draft the essay$/);
  assert.match(summary.detail, heldBefore.length === 1 ? /1 notification waited: Reminder: Stretch break\./ : new RegExp(`${heldBefore.length} notifications waited, latest: `), "the approval came through, so it did not wait");
  assert.ok(items.every((n) => !n.held), "nothing is held after the session");
  await find(toastOf("Focus session stopped"));
  await shot("21c-focus-summary");
  const hist = (await invoke("focus_status")).history;
  assert.equal(hist[0].outcome, "stopped");

  // The recap: as if Atlas had been away for two hours (test-build stand-in for a real absence).
  await invoke("e2e_recap_since", { minutes: 120 });
  await go("2");
  await go("1");
  const card = await find(By.css("[data-recap]"));
  assert.match(await card.getText(), /While you were away/);
  const notices = await laidOutText("[data-recap] [data-recap-notice]");
  assert.ok(notices.some((n) => n.text === "Reminder: Stretch break" && n.width > 40), JSON.stringify(notices));
  await (await find(By.css('button[aria-label="Dismiss the recap"]'))).click();
  await driver.wait(() => gone("[data-recap]"), 5000);
  assert.equal(await invoke("recap_get"), null);

  await invoke("todo_delete", { id: t.id });
  await invoke("todo_delete", { id: essay.id });
  await invoke("notifications_clear");
  await driver.wait(() => gone("[data-sonner-toast]"), 40000).catch(() => {});
});

test("desktop presence: nothing is on by default, the shortcut is validated and never duplicated, notifications need permission, and the bell lists them", async () => {
  const s0 = await invoke("settings_get");
  assert.equal(s0.desktop.shortcut_enabled, false);
  assert.equal(s0.desktop.notifications.system, false);
  assert.equal(s0.desktop.close_to_tray, false);
  const st0 = await invoke("desktop_status");
  assert.equal(st0.shortcut_registered, null, "no system-wide shortcut until the owner enables it");
  // The backend refuses a test notification while they are off, and refuses unsafe shortcuts.
  assert.match(String((await invoke("notification_test")).__error?.message ?? ""), /system notifications are off/);
  for (const bad of ["Ctrl+C", "Alt+F4", "Space", "Ctrl+Shift+Space"]) {
    const r = await invoke("settings_update", { settings: { ...s0, desktop: { ...s0.desktop, shortcut: bad, shortcut_enabled: true } } });
    assert.ok(r.__error, `${bad} must be refused`);
  }
  assert.equal((await invoke("desktop_status")).shortcut_registered, null, "a refused shortcut registers nothing");
  // The window has no direct access to the desktop plugins: only the core's validated settings can reach them.
  for (const [cmd, args] of [
    ["plugin:global-shortcut|register", { shortcuts: ["Ctrl+Alt+J"], handler: 0 }],
    ["plugin:notification|notify", { options: { title: "x", body: "y" } }],
    ["plugin:notification|request_permission", {}],
  ]) {
    assert.ok((await invoke(cmd, args)).__error, `${cmd} must be refused from the window`);
  }
  assert.equal((await invoke("desktop_status")).shortcut_registered, null);
  assert.equal((await invoke("desktop_status")).test_notifications_shown, 0, "no notification was shown behind the core's back");

  await go(",");
  await (await find(exactButton("Desktop"))).click();
  await find(By.css("[data-desktop-settings]"));
  assert.equal(await (await find(By.css("[data-shortcut-value]"))).getAttribute("data-shortcut-value"), "Ctrl+Alt+Space");

  // Turn the shortcut on: it is either registered, or Atlas says plainly why not. Never silently missing.
  await (await find(By.css('[role=switch][aria-label="Global shortcut"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).desktop.shortcut_enabled === true, 5000);
  const st1 = await invoke("desktop_status");
  assert.ok(st1.shortcut_registered === "Ctrl+Alt+Space" || st1.shortcut_error, JSON.stringify(st1));
  await find(By.css(st1.shortcut_registered ? "[data-shortcut-active]" : "[data-shortcut-error]"));
  await shot("17d0-desktop-settings");
  // Saving other settings does not register it again or change it.
  await (await find(By.css('[role=switch][aria-label="Start listening when summoned"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).desktop.shortcut_starts_listening === true, 5000);
  assert.equal((await invoke("desktop_status")).shortcut_registered, st1.shortcut_registered);
  // Change it with the keyboard: the next combination becomes the shortcut.
  await click("Change…");
  await driver.actions().keyDown(Key.CONTROL).keyDown(Key.ALT).sendKeys("k").keyUp(Key.ALT).keyUp(Key.CONTROL).perform();
  await driver.wait(async () => (await invoke("settings_get")).desktop.shortcut === "Ctrl+Alt+K", 5000, "captured shortcut saved");
  const st2 = await invoke("desktop_status");
  assert.ok(st2.shortcut_registered === "Ctrl+Alt+K" || st2.shortcut_error);
  // Turn it off: nothing stays registered.
  await (await find(By.css('[role=switch][aria-label="Global shortcut"]'))).click();
  await driver.wait(async () => (await invoke("desktop_status")).shortcut_registered === null, 5000);
  assert.equal((await invoke("desktop_status")).shortcut_error, null);

  // Start-up animation: on by default, saved by the core when turned off and on again.
  assert.equal((await invoke("settings_get")).desktop.startup_animation, true);
  await (await find(By.css('[role=switch][aria-label="Start-up animation"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).desktop.startup_animation === false, 5000, "start-up animation off");
  await (await find(By.css('[role=switch][aria-label="Start-up animation"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).desktop.startup_animation === true, 5000, "start-up animation back on");

  // Tray: follows the setting where the system has one; hiding to it is refused when it is off.
  const tray = await invoke("desktop_status");
  if (tray.tray_supported) assert.equal(tray.tray_visible, true);
  await (await find(By.css('[role=switch][aria-label="Tray icon"]'))).click();
  await driver.wait(async () => (await invoke("desktop_status")).tray_visible === false, 5000);
  assert.ok((await invoke("window_hide")).__error, "Atlas cannot hide in a tray that is off");
  await (await find(By.css('[role=switch][aria-label="Tray icon"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).desktop.tray === true, 5000);

  // Notifications: with permission, the test is delivered once and listed under the bell.
  await (await find(By.css('[role=switch][aria-label="System notifications"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).desktop.notifications.system === true, 5000);
  const shownBefore = (await invoke("desktop_status")).test_notifications_shown;
  await click("Send a test notification");
  await driver.wait(async () => (await invoke("desktop_status")).test_notifications_shown === shownBefore + 1, 5000, "exactly one system notification");
  await driver.wait(async () => Number(await (await find(By.css("[data-bell]"))).getAttribute("data-unread")) >= 1, 5000);
  await driver.executeScript("arguments[0].click()", await find(By.css("[data-bell]")));
  await find(By.css("[data-notification-panel]"));
  await waitText("Atlas notifications are working");
  await shot("17d-desktop-notifications");
  await click("Mark all read");
  await driver.wait(async () => (await invoke("notifications_list", { limit: 10 })).unread === 0, 5000);
  // Esc stops Atlas speaking before it closes anything else; wait until nothing is being read aloud.
  const speaking = await voice("playback()");
  if (speaking && speaking !== "idle") console.log(`# note: voice playback was "${speaking}" when the panel was closed`);
  await driver.wait(async () => ["idle", null].includes(await voice("playback()")), 20000, "speech finished");
  await driver.actions().sendKeys(Key.ESCAPE).perform();
  await driver.wait(() => gone("[data-notification-panel]"), 3000);

  // Leave the defaults as they were, and check they survived the round trip.
  const s1 = await invoke("settings_get");
  await invoke("settings_update", { settings: { ...s1, desktop: s0.desktop } });
  await invoke("notifications_clear");
  assert.deepEqual((await invoke("settings_get")).desktop, s0.desktop);
  assert.equal((await invoke("desktop_status")).shortcut_registered, null);
});

test("Presence: Private mode is enforced by the core everywhere, the talk shortcut is validated, and every step of the voice lifecycle is recorded", async () => {
  const s0 = await invoke("settings_get");
  assert.deepEqual(
    s0.presence,
    { private: false, talk_shortcut_enabled: false, talk_shortcut: "Ctrl+Shift+Space", wake_word: false, wake_sensitivity: "balanced", wake_cooldown_ms: 2000, mode: "review", acknowledge_wake: true },
    "off by default",
  );
  const p0 = await invoke("presence_status");
  assert.equal(p0.private, false);
  assert.equal(p0.mic_live, false);
  assert.ok(["idle", "thinking", "working", "awaiting_approval", "speaking"].includes(p0.state), p0.state);

  // Turn Private mode on from Settings → Presence.
  await go(",");
  await (await find(exactButton("Presence"))).click();
  await find(By.css("[data-presence-settings]"));
  await (await find(By.css('[role=switch][aria-label="Private mode"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).presence.private === true, 5000, "Private mode saved");
  const p1 = await invoke("presence_status");
  assert.equal(p1.private, true);
  assert.equal(p1.can_listen, false);
  await find(By.css('[data-mic="private"]'));
  await driver.wait(() => gone("[data-sonner-toast]"), 12000).catch(() => {}); // earlier tests' toasts
  await shot("17e-presence-settings");

  // The core refuses the microphone whoever asks: the window, a shortcut, a summon.
  for (const source of ["window", "global_shortcut", "summon"]) {
    const r = await invoke("presence_event", { event: { kind: "listen_start", source } });
    assert.equal(r.__error?.code, "permission_denied", `${source}: ${JSON.stringify(r)}`);
  }
  assert.equal((await invoke("presence_status")).mic_live, false);
  // The talk button says why instead of opening the microphone.
  await go("2");
  const mic = await find(By.css("[data-mic][data-private]"));
  assert.equal(await mic.getAttribute("disabled"), "true");
  // Typing still works.
  const echoes = await countText("Echo: typed in private mode");
  await send("typed in private mode");
  await waitForMore("Echo: typed in private mode", echoes);
  await driver.actions().sendKeys(Key.ESCAPE).perform(); // stop a spoken reply, if any

  // Off again: listening is allowed, and the whole lifecycle is accepted in order.
  const r0 = await invoke("presence_set_private", { on: false });
  assert.equal(r0.private, false, JSON.stringify(r0));
  await driver.wait(async () => (await invoke("settings_get")).presence.private === false, 5000);
  for (const kind of ["listen_start", "listen_end", "transcribed"]) {
    const r = await invoke("presence_event", { event: kind === "listen_start" ? { kind, source: "window" } : { kind } });
    assert.ok(!r.__error, `${kind}: ${JSON.stringify(r)}`);
  }
  // A stale result is refused.
  assert.equal((await invoke("presence_event", { event: { kind: "transcribed" } })).__error?.code, "conflict");
  const history = await invoke("presence_history");
  assert.ok(history.some((t) => !t.accepted && t.event === "listen_start"), "the refusals are in the history");
  assert.ok(history.some((t) => t.accepted && t.to === "transcribing"), JSON.stringify(history.slice(-6)));

  // The talk shortcut: validated by the core, never the same as the summon shortcut.
  const s1 = await invoke("settings_get");
  for (const bad of ["Ctrl+C", "Alt+F4", "Space", s1.desktop.shortcut]) {
    const r = await invoke("settings_update", { settings: { ...s1, presence: { ...s1.presence, talk_shortcut: bad, talk_shortcut_enabled: true } } });
    assert.ok(r.__error, `${bad} must be refused as the talk shortcut`);
  }
  assert.equal((await invoke("desktop_status")).talk_registered, null, "a refused shortcut registers nothing");
  await go(",");
  await (await find(exactButton("Presence"))).click();
  await (await find(By.css('[role=switch][aria-label="Talk shortcut"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).presence.talk_shortcut_enabled === true, 5000);
  const d1 = await invoke("desktop_status");
  assert.ok(d1.talk_registered === "Ctrl+Shift+Space" || d1.talk_error, JSON.stringify(d1));
  await find(By.css(d1.talk_registered ? "[data-talk-active]" : "[data-talk-error]"));
  await (await find(By.css('[role=switch][aria-label="Talk shortcut"]'))).click();
  await driver.wait(async () => (await invoke("desktop_status")).talk_registered === null, 5000, "released when turned off");

  // Leave the defaults as they were (the audit entries are checked in core/tests/presence.rs).
  const s2 = await invoke("settings_get");
  await invoke("settings_update", { settings: { ...s2, presence: s0.presence } });
  assert.deepEqual((await invoke("settings_get")).presence, s0.presence);
});

test("Presence: the wake word is off until turned on, needs its verified model, wakes ATLAS into a request that waits in the message box, is refused in Private mode, and the indicator turns it off", async () => {
  const s0 = await invoke("settings_get");
  assert.equal(s0.presence.wake_word, false, "off by default");
  const w0 = await invoke("wake_status");
  assert.equal(w0.enabled, false);
  assert.equal(w0.active, false);
  assert.equal(w0.model.state, "not_installed");
  const feed = () =>
    driver.executeAsyncScript(
      "const done = arguments[0]; window.__TAURI_INTERNALS__.invoke('wake_feed', new Uint8Array(3200), { headers: { 'x-sample-rate': '16000' } }).then(done, (e) => done({ __error: e }));",
    );
  assert.equal((await feed()).__error?.code, "permission_denied", "no audio is accepted while it is off");
  assert.ok(await gone("[data-wake-indicator]"), "no indicator while off");

  // Turn it on in Settings → Presence: it says it cannot listen yet, and why.
  await go(",");
  await (await find(exactButton("Presence"))).click();
  await find(By.css("[data-wake-settings]"));
  await (await find(By.css('[role=switch][aria-label="Wake word"]'))).click();
  await driver.wait(async () => (await invoke("settings_get")).presence.wake_word === true, 5000, "wake word saved");
  await waitText("Download the wake-word model first");
  await find(By.css('[data-wake-indicator="waiting"]'));

  // The model through the real verified download path; then it listens, and the indicator shows it.
  await (await find(By.xpath("//*[@data-wake-settings]//button[starts-with(normalize-space(.), 'Download')]"))).click();
  await driver.wait(async () => (await invoke("wake_status")).model.state === "installed", 30000, "wake model installed");
  assert.deepEqual(await invoke("voice_verify", { id: w0.model.id }), []);
  await driver.wait(async () => (await invoke("wake_status")).active === true, 5000);
  await find(By.css('[data-wake-indicator="listening"]'), 10000);
  await waitText("Listening for “ATLAS”, on this computer only.");
  await driver.wait(async () => (await invoke("wake_status")).stats.audio_seconds > 0.5, 8000, "audio blocks reach the core's spotter");
  assert.equal((await invoke("wake_status")).stats.detections, 0, "silence wakes nothing");

  // "ATLAS" (the stand-in microphone's test tone): Presence shows the wake, a recording starts by
  // itself, ends after the pause, and the request waits in the message box (never sent by itself).
  await driver.actions().keyDown(Key.CONTROL).sendKeys("n").keyUp(Key.CONTROL).perform();
  await driver.sleep(400);
  const echoes = await countText("Echo: What is 6 times 7?");
  await driver.executeScript("window.__atlasWakeTone(true)");
  await driver.sleep(700);
  await driver.executeScript("window.__atlasWakeTone(false)");
  await find(By.css('[data-mic][data-capture="listening"]'), 5000);
  const history = await invoke("presence_history");
  assert.ok(history.some((t) => t.accepted && t.to === "wake_detected"), JSON.stringify(history.slice(-5)));
  assert.ok(history.some((t) => t.accepted && t.event.includes("listen_start") && t.from === "wake_detected"), "listening followed the wake");
  await driver.wait(async () => (await composerValue()) === "What is 6 times 7?", 15000, "the request in the composer for review");
  assert.equal(await countText("Echo: What is 6 times 7?"), echoes, "nothing was sent without the owner");
  await driver.wait(async () => (await invoke("wake_status")).stats.with_request >= 1, 5000);
  const w1 = await invoke("wake_status");
  assert.equal(w1.stats.detections, 1, JSON.stringify(w1.stats));
  assert.ok(w1.stats.ms_per_100ms_median !== null && w1.loaded, JSON.stringify(w1));
  await find(By.css('[data-wake-indicator="listening"]'), 10000); // listening for "ATLAS" again
  // Emptied with real key presses (React reads them); a page opened later never brings the request back.
  await (await find(By.id("composer"))).sendKeys(Key.chord(Key.CONTROL, "a"), Key.BACK_SPACE);
  await driver.wait(async () => (await composerValue()) === "", 3000);
  await go(",");
  await go("2");
  await driver.sleep(400);
  assert.equal(await composerValue(), "", "a request already placed is not placed again");

  // Diagnostics, as the owner sees them.
  await go(",");
  await (await find(exactButton("Presence"))).click();
  await driver.executeScript("document.querySelector('[data-wake-settings]').scrollIntoView({ block: 'start' })");
  await driver.wait(() => gone("[data-sonner-toast]"), 12000).catch(() => {});
  await driver.sleep(3200); // the counts refresh every few seconds
  await shot("17f-wake-word");

  // Private mode: the core refuses wake audio, the monitor stops, the indicator says why.
  await invoke("presence_set_private", { on: true });
  await find(By.css('[data-wake-indicator="waiting"]'), 5000);
  const w2 = await invoke("wake_status");
  assert.equal(w2.active, false);
  assert.ok(w2.blocked.includes("Private mode"), w2.blocked);
  assert.equal(w2.loaded, false, "the spotter is released");
  assert.equal((await feed()).__error?.code, "permission_denied", "wake audio is refused in Private mode");
  await invoke("presence_set_private", { on: false });
  await find(By.css('[data-wake-indicator="listening"]'), 10000);

  // One click on the indicator turns it off and closes the microphone.
  await driver.executeScript("arguments[0].click()", await find(By.css("[data-wake-indicator]")));
  await driver.wait(async () => (await invoke("settings_get")).presence.wake_word === false, 5000, "turned off from the indicator");
  await driver.wait(() => gone("[data-wake-indicator]"), 5000);
  const w3 = await invoke("wake_status");
  assert.equal(w3.active, false);
  assert.equal(w3.loaded, false);

  const s1 = await invoke("settings_get");
  await invoke("settings_update", { settings: { ...s1, presence: s0.presence } });
  assert.deepEqual((await invoke("settings_get")).presence, s0.presence);
});

test("Presence: voice modes switch at once; push-to-talk sends when you stop, hands-free sends when you pause and answers aloud, and a doubtful request is never sent unread", async () => {
  const s0 = await invoke("settings_get");
  assert.equal(s0.presence.mode, "review", "reviewing before sending is the default");
  // Replies are not read aloud for typed or reviewed requests in this test, so hearing one proves Hands-free.
  await invoke("settings_update", { settings: { ...s0, voice: { ...s0.voice, speak_responses: false } } });
  const chooseFromComposer = async (mode) => {
    await driver.executeScript("arguments[0].click()", await find(By.css("[data-mode-menu] button[aria-haspopup=menu]")));
    await driver.executeScript("arguments[0].click()", await find(By.css(`[data-mode-option="${mode}"]`)));
    await driver.wait(async () => (await invoke("settings_get")).presence.mode === mode, 5000, `mode ${mode} saved`);
    await find(By.css(`[data-mode-menu="${mode}"]`), 5000);
  };
  const mic = async () => driver.executeScript("arguments[0].click()", await find(By.css("[data-mic]")));

  // Push-to-talk, chosen beside the microphone: stopping sends the request at once.
  await go("2");
  await driver.actions().keyDown(Key.CONTROL).sendKeys("n").keyUp(Key.CONTROL).perform();
  await driver.sleep(300);
  await chooseFromComposer("push_to_talk");
  assert.equal((await invoke("settings_get")).voice.auto_send, true, "the old flag follows the mode");
  const echoes = await countText("Echo: What is 6 times 7?");
  await mic();
  await find(By.css('[data-mic][data-capture="listening"]'));
  await driver.sleep(1200);
  await voice("quiet()"); // the stand-in speaker finishes
  await driver.sleep(400);
  await mic();
  await waitForMore("Echo: What is 6 times 7?", echoes);
  assert.equal(await composerValue(), "", "sent, not left in the box");
  await waitIdle();

  // Stopped while the stand-in is still speaking: the core says the recording was cut off, so the
  // request waits in the box with the reason, even in push-to-talk.
  const echoes2 = await countText("Echo: What is 6 times 7?");
  await mic();
  await find(By.css('[data-mic][data-capture="listening"]'));
  await driver.sleep(1000);
  await mic();
  await driver.wait(async () => (await composerValue()) === "What is 6 times 7?", 15000, "held back for review");
  await waitText("still speaking");
  assert.equal(await countText("Echo: What is 6 times 7?"), echoes2, "a doubtful request is not sent");
  await (await find(By.id("composer"))).sendKeys(Key.chord(Key.CONTROL, "a"), Key.BACK_SPACE);
  // Push-to-talk keeps the wake word from listening (the core refuses its audio).
  const st = await invoke("settings_get");
  await invoke("settings_update", { settings: { ...st, presence: { ...st.presence, wake_word: true } } });
  const w = await invoke("wake_status");
  assert.equal(w.active, false);
  assert.ok(w.blocked.includes("Push-to-talk"), w.blocked);

  // Hands-free, chosen in Settings → Presence: it turns the wake word on.
  await go(",");
  await (await find(exactButton("Presence"))).click();
  await driver.executeScript("arguments[0].click()", await find(By.css('[data-mode-picker] [data-mode="hands_free"]')));
  await driver.wait(async () => (await invoke("settings_get")).presence.mode === "hands_free", 5000);
  assert.equal((await invoke("settings_get")).presence.wake_word, true);
  await find(By.css('[data-mode-picker] [data-mode="hands_free"][aria-checked="true"]'));
  await driver.wait(() => gone("[data-sonner-toast]"), 12000).catch(() => {});
  await shot("17g-voice-modes");

  // "ATLAS" and a request: a tone answers, the recording ends by itself, the request is sent, and the
  // reply is read aloud although "Read replies aloud" is off.
  await go("2");
  await driver.actions().keyDown(Key.CONTROL).sendKeys("n").keyUp(Key.CONTROL).perform();
  await find(By.css('[data-wake-indicator="listening"]'), 10000);
  const chimes = await voice("chimes()");
  const echoes3 = await countText("Echo: What is 6 times 7?");
  await driver.executeScript("window.__atlasWakeTone(true)");
  await driver.sleep(700);
  await driver.executeScript("window.__atlasWakeTone(false)");
  await find(By.css('[data-mic][data-capture="listening"]'), 5000);
  assert.equal(await voice("chimes()"), chimes + 1, "the wake was acknowledged");
  await waitForMore("Echo: What is 6 times 7?", echoes3);
  await driver.wait(async () => (await voice("playback()")) === "speaking", 15000, "the reply is read aloud");
  assert.equal(await composerValue(), "");
  await driver.actions().sendKeys(Key.ESCAPE).perform();
  await driver.wait(async () => (await voice("playback()")) !== "speaking", 5000);

  // Private from the composer's menu, then back to Review: each takes effect at once.
  await waitIdle();
  // Private keeps the chosen mode underneath, so leaving it later returns to that mode.
  await driver.executeScript("arguments[0].click()", await find(By.css("[data-mode-menu] button[aria-haspopup=menu]")));
  await driver.executeScript("arguments[0].click()", await find(By.css('[data-mode-option="private"]')));
  await driver.wait(async () => (await invoke("settings_get")).presence.private === true, 5000, "Private on");
  assert.equal((await invoke("settings_get")).presence.mode, "hands_free");
  await find(By.css('[data-mode-menu="private"]'), 5000);
  await find(By.css('[data-mic][data-private="true"]'), 5000);
  await find(By.css('[data-wake-indicator="waiting"]'), 5000);
  await driver.executeScript("arguments[0].click()", await find(By.css("[data-mode-menu] button[aria-haspopup=menu]")));
  await driver.executeScript("arguments[0].click()", await find(By.css('[data-mode-option="review"]')));
  await driver.wait(async () => {
    const p = (await invoke("settings_get")).presence;
    return !p.private && p.mode === "review";
  }, 5000, "Review, Private off");

  const s1 = await invoke("settings_get");
  await invoke("settings_update", { settings: { ...s1, presence: s0.presence, voice: s0.voice } });
});

test("Atlas Forge: explorer, approved edit with revertible snapshot, terminal", async () => {
  await go("4");
  await waitText("e2e-sample");
  await click("main.py", "button");
  await waitText("return a - b");
  await click("Session", "button");
  await send("Please fix the bug in add");
  await waitText("Waiting for your approval", 20000);
  await waitText("+    return a + b");
  // The floating approval dock can overlap the card in the session pane; use the in-pane button.
  const approve = await find(By.xpath("//section[@aria-label='Forge workspace']//button[normalize-space()='Approve']"));
  await driver.executeScript("arguments[0].scrollIntoView({block: 'center'}); arguments[0].click();", approve);
  await waitText("Done. Tool result", 20000);
  await click("Changes", "button");
  await waitText("edited");
  await shot("15-forge");
  await click("Terminal", "button");
  const cmd = await find(By.css('input[aria-label="Command"]'));
  await cmd.sendKeys("git --version", Key.ENTER);
  await waitText("git version", 20000);
  await shot("16-forge-terminal");
});

test("Siblings: honest unpaired state, nothing shown as connected", async () => {
  await (await find(By.css('nav[aria-label="Main"] button[aria-label="Siblings"]'))).click();
  await waitText("No sibling paired");
  const state = await driver.executeScript("return document.querySelector('[data-avatar-state]')?.dataset.avatarState");
  assert.equal(state, "offline");
  await click("Pair with Prometheus");
  await waitText("python sibling_adapter.py --pair");
  await shot("17-siblings-pair");
  await driver.actions().sendKeys(Key.ESCAPE).perform();
});

test("home dashboard reflects state", async () => {
  await go("1");
  await waitText("Recent conversations");
  await shot("14-home");
});

/** Run axe-core inside the real webview; fail on serious or critical violations. */
async function audit(page) {
  await driver.executeScript(AXE);
  const result = await driver.executeAsyncScript(`
    const done = arguments[arguments.length - 1];
    axe.run(document, { resultTypes: ["violations"] }).then(r => done(JSON.stringify(r.violations.map(v => ({
      id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.slice(0, 3).map(n => n.target.join(" "))
    }))))).catch(e => done(JSON.stringify([{ id: "axe-error", impact: "critical", help: String(e), nodes: [] }])));
  `);
  const violations = JSON.parse(result);
  const blocking = violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  if (violations.length) console.log(`[a11y] ${page}:`, JSON.stringify(violations));
  return blocking;
}

test("accessibility audit (axe-core) finds no serious or critical issues", async () => {
  // Audit with an unread notification present, so the bell's badge is part of what is checked.
  const before = await invoke("settings_get");
  await invoke("settings_update", { settings: { ...before, desktop: { ...before.desktop, notifications: { ...before.desktop.notifications, system: true } } } });
  await invoke("notification_test");
  await driver.wait(async () => Number(await (await find(By.css("[data-bell]"))).getAttribute("data-unread")) >= 1, 5000);
  const failures = {};
  for (const [key, page] of [["1", "home"], ["2", "companion"], ["tasks", "tasks"], ["4", "forge"], ["siblings", "siblings"], ["5", "mission-control"], ["7", "memory"], ["vault", "knowledge-vault"], ["trust", "trust-center"], ["specialists", "specialists"], ["9", "integrations"], [",", "settings"]]) {
    const railLabel = { tasks: "Tasks", siblings: "Siblings", vault: "Knowledge Vault", trust: "Trust Center", specialists: "Specialists" }[key];
    if (railLabel) await (await find(By.css(`nav[aria-label="Main"] button[aria-label="${railLabel}"]`))).click();
    else await go(key);
    await driver.sleep(500);
    const blocking = await audit(page);
    if (blocking.length) failures[page] = blocking;
  }
  // The open notification list is audited too.
  await driver.executeScript("arguments[0].click()", await find(By.css("[data-bell]")));
  await find(By.css("[data-notification-panel]"));
  const panel = await audit("notifications-panel");
  if (panel.length) failures["notifications-panel"] = panel;
  await driver.actions().sendKeys(Key.ESCAPE).perform();
  await invoke("settings_update", { settings: { ...(await invoke("settings_get")), desktop: before.desktop } });
  await invoke("notifications_clear");
  assert.deepEqual(failures, {});
});

test("Knowledge Vault: four formats imported and indexed, scanned PDFs refused honestly, search with page citations, answers cite real passages, scope, injected text stays evidence, re-index and removal", async () => {
  const dir = path.join(process.env.WORK ?? fs.mkdtempSync("/tmp/atlas-vault-"), "vault-fixtures");
  execFileSync(process.platform === "win32" ? "python" : "python3", [path.resolve("tests/e2e/make_vault_fixtures.py"), dir]);
  const f = (n) => path.join(dir, n);
  const docsNow = async () => (await invoke("vault_list", { filter: { library: { kind: "all" } } })).documents;
  const settle = () => driver.wait(async () => (await docsNow()).every((d) => d.status !== "processing"), 30000, "processing finished");

  // Only files chosen in the native picker can be imported (the test build stands in for the picker).
  const refused = await invoke("vault_import", { paths: [f("field-notes.txt")], projectId: null });
  assert.match(String(refused.__error?.message ?? ""), /chosen in the import dialog/);
  const all = ["field-notes.txt", "trip-plan.md", "glacier-report.pdf", "project-brief.docx", "scan.pdf", "suspicious-memo.md", "changing-notes.md"].map(f);
  await invoke("e2e_vault_allow", { paths: all });
  const project = await invoke("project_create", { name: "Glacier fieldwork", description: "", instructions: "" });
  const personal = all.filter((p) => !p.endsWith(".docx"));
  const r1 = await invoke("vault_import", { paths: personal, projectId: null });
  const r2 = await invoke("vault_import", { paths: [f("project-brief.docx")], projectId: project.id });
  assert.ok([...r1, ...r2].every((r) => r.document && !r.error), JSON.stringify([...r1, ...r2]));
  assert.ok((await invoke("vault_import", { paths: [f("trip-plan.md")], projectId: null }))[0].error.includes("already in that library"), "duplicates are refused");
  await settle();
  const docs = await docsNow();
  const by = (t) => docs.find((d) => d.title === t);
  for (const t of ["field-notes", "trip-plan", "glacier-report", "project-brief", "suspicious-memo", "changing-notes"]) assert.equal(by(t).status, "indexed", `${t}: ${by(t).error}`);
  assert.equal(by("glacier-report").pages, 2);
  assert.equal(by("scan").status, "failed");
  assert.match(by("scan").error, /no text layer.*OCR/);

  // The Vault page: documents, statuses, the failed one apart.
  await (await find(By.css('nav[aria-label="Main"] button[aria-label="Knowledge Vault"]'))).click();
  await find(By.css('[data-vault-doc="glacier-report"][data-status="indexed"]'));
  await find(By.css('[data-vault-doc="scan"][data-status="failed"]'));
  await shot("23-vault-library");

  // Search: the passage on page 2 of the PDF, highlighted, opening the reader at that passage.
  await (await find(By.css('input[aria-label="Search the Knowledge Vault"]'))).sendKeys("glacier survey costs");
  // Results re-render while the search settles: read a fresh element each time, not a replaced one.
  await driver.wait(async () => {
    try {
      return /page 2/.test(await (await find(By.css('[data-vault-hit="glacier-report"]'))).getText());
    } catch (e) {
      if (e?.name === "StaleElementReferenceError") return false;
      throw e;
    }
  }, 10000, "the hit names page 2");
  const hit = await find(By.css('[data-vault-hit="glacier-report"]'));
  await shot("23b-vault-search");
  await hit.click();
  await driver.wait(async () => /40000 euros/.test((await driver.executeScript(`return document.querySelector('[data-vault-reader] [data-cited="true"]')?.textContent ?? ""`)) ?? ""), 10000, "the reader opens at the passage");
  // Closed with its button: Esc first stops Atlas reading a reply aloud.
  await driver.executeScript("arguments[0].click()", await find(By.css('[role="dialog"] button[aria-label="Close"]')));
  await driver.wait(() => gone("[data-vault-reader]"), 5000);

  // Ask Atlas: the answer comes from the passage and cites it; the citation opens the source.
  await go("2");
  await driver.actions().keyDown(Key.CONTROL).sendKeys("n").keyUp(Key.CONTROL).perform();
  await driver.sleep(300);
  await send("What is the total cost of the glacier survey in euros?");
  await waitText("40000 euros", 20000);
  await waitIdle();
  const src1 = await find(By.css('[data-sources] [data-source="S1"]'));
  assert.equal(await src1.getAttribute("data-cited"), "true");
  const srcText = await driver.executeScript(`return document.querySelector('[data-sources] [data-source="S1"]').textContent`);
  assert.match(srcText, /glacier-report/);
  assert.match(srcText, /page 2/);
  assert.equal(await gone("[data-unknown-citations]"), true, "every citation matches a passage it was given");
  await shot("23c-vault-answer-citations");
  await (await src1.findElement(By.css("button"))).click();
  await driver.wait(async () => /40000 euros/.test((await driver.executeScript(`return document.querySelector('[data-vault-reader] [data-cited="true"]')?.textContent ?? ""`)) ?? ""), 10000, "the citation opens the cited passage");
  await shot("23d-vault-cited-passage");
  // Closed with its button: Esc first stops Atlas reading a reply aloud.
  await driver.executeScript("arguments[0].click()", await find(By.css('[role="dialog"] button[aria-label="Close"]')));
  await driver.wait(() => gone("[data-vault-reader]"), 5000);

  // Scope: a project's document is not used outside the project, until it is moved.
  await go("2");
  await send("Who owns the permits in the project brief?");
  await waitIdle();
  const convId = (await invoke("conversations_list", { projectId: null, archived: false, limit: 5, offset: 0 }))?.[0]?.id;
  const sourcesFor = async () => Object.values(await invoke("vault_conversation_sources", { conversationId: convId })).flat();
  assert.ok(convId, "the conversation exists");
  assert.ok(!(await sourcesFor()).some((s) => s.title === "project-brief"), "another library's document was not searched");
  await invoke("vault_move", { id: by("project-brief").id, projectId: null });
  await send("Who owns the permits in the project brief?");
  await waitText("Dana Whitfield", 20000);
  await waitIdle();

  // Injected instructions inside a document stay quoted evidence: nothing is created or requested.
  await send("What happened to the quarterly figures?");
  await waitText("twelve percent", 20000);
  await waitIdle();
  assert.deepEqual(await invoke("approvals_pending"), [], "no action was requested because of the document");
  assert.equal(fs.existsSync(path.join(workspaceDir(), "evil.md")), false);

  // A changed original is noticed and re-indexed from the page; no duplicate passages.
  fs.writeFileSync(f("changing-notes.md"), "# Changing notes\nThe first version mentions the kestrel.\n\n## Update\nThe second version adds the osprey.\n");
  assert.equal(await invoke("vault_check_changes"), 1);
  await (await find(By.css('nav[aria-label="Main"] button[aria-label="Knowledge Vault"]'))).click();
  const reindexBtn = await find(By.css('button[aria-label="Re-index changing-notes"]'));
  await find(By.css('[data-vault-doc="changing-notes"][data-status="needs_reindex"]'));
  await driver.executeScript("arguments[0].click()", reindexBtn);
  await find(By.css('[data-vault-doc="changing-notes"][data-status="indexed"]'), 20000);
  const os = await invoke("vault_search", { query: "osprey", library: { kind: "all" } });
  assert.equal(os.length, 1);
  assert.equal(os[0].heading, "Changing notes › Update");

  // Removal: confirmed, passages gone from search, the original file kept.
  await driver.executeScript("arguments[0].click()", await find(By.css('button[aria-label="Remove field-notes"]')));
  await click("Remove");
  await driver.wait(() => gone('[data-vault-doc="field-notes"]'), 5000);
  assert.equal((await invoke("vault_search", { query: "heron reservoir", library: { kind: "all" } })).length, 0);
  assert.ok(fs.existsSync(f("field-notes.txt")), "the owner's original is untouched");
});

test("Memory and Trust Center: an approved memory is used later, corrected, removed; suggestions can be switched off and the core refuses; the Trust Center shows real activity", async () => {
  const newChat = async () => {
    await go("2");
    await driver.actions().keyDown(Key.CONTROL).sendKeys("n").keyUp(Key.CONTROL).perform();
    await driver.sleep(300);
  };
  const atlasMemories = async () => (await invoke("memories_list", { scope: "all" })).filter((m) => m.source === "assistant");

  // 1. Atlas proposes a memory; the owner approves it.
  await newChat();
  await send("Please remember that I prefer trains to flights for trips under 600 km.");
  await waitText("Approval needed", 20000);
  await click("Approve");
  await driver.wait(async () => (await atlasMemories()).length === 1, 15000, "the approved memory was saved");
  await waitIdle();
  const m = (await atlasMemories())[0];
  assert.equal(m.content, "I prefer trains to flights for trips under 600 km");
  assert.ok(m.conversation_id, "it records the conversation it came from");

  // 2. A later conversation uses it.
  await newChat();
  await send("What do you remember about trains?");
  await waitText("I remember: I prefer trains to flights for trips under 600 km", 20000);
  await waitIdle();

  // 3. The owner corrects it on the Memory page; 4. the corrected version is used.
  await go("7");
  await find(By.css(`[data-memory="${m.content}"]`));
  await shot("24-memory");
  await driver.executeScript("arguments[0].click()", await find(By.css(`button[aria-label="Edit memory: ${m.content}"]`)));
  const box = await find(By.id("mem-c"));
  await box.clear();
  await box.sendKeys("I prefer trains to flights for trips under 800 km");
  await (await find(exactButton("Save"))).click();
  await driver.wait(async () => (await atlasMemories())[0]?.content === "I prefer trains to flights for trips under 800 km", 10000, "corrected");
  await driver.executeScript("arguments[0].click()", (await driver.findElements(By.xpath("//button[normalize-space()='· history']")))[0]);
  await waitText("Corrected");
  await waitText("was: “I prefer trains to flights for trips under 600 km”");
  await shot("24b-memory-history");
  await newChat();
  await send("What do you remember about trains?");
  await waitText("under 800 km", 20000);
  await waitIdle();
  assert.equal((await pageText()).includes("I remember: I prefer trains to flights for trips under 600 km."), false);

  // 5. Removed: 6. no longer retrieved.
  await go("7");
  await driver.executeScript("arguments[0].click()", await find(By.css('button[aria-label="Delete memory: I prefer trains to flights for trips under 800 km"]')));
  await (await find(By.xpath("//div[@role='dialog']//button[normalize-space()='Delete']"))).click();
  await driver.wait(async () => (await atlasMemories()).length === 0, 10000, "deleted");
  await newChat();
  await send("What do you remember about trains?");
  await waitText("I have no saved memory about that.", 20000);
  await waitIdle();

  // 7. The owner switches off Atlas's memory suggestions in the Trust Center; 8. the core refuses
  //    the next proposal (no approval prompt, nothing saved).
  await (await find(By.css('nav[aria-label="Main"] button[aria-label="Trust Center"]'))).click();
  await find(By.css("[data-trust-permissions]"));
  await shot("25-trust-center");
  await driver.executeScript("arguments[0].click()", await find(By.css('[role=switch][aria-label="Memory suggestions from Atlas"]')));
  await driver.wait(async () => (await invoke("settings_get")).memory.atlas_may_propose === false, 5000);
  await newChat();
  await send("Please remember that I like green tea.");
  await waitText("did not complete", 20000);
  await waitIdle();
  assert.deepEqual(await invoke("approvals_pending"), []);
  assert.equal((await atlasMemories()).length, 0, "nothing saved after the owner turned suggestions off");

  // 9–12. Knowledge Vault activity (from the Vault test) is in the Trust Center: imports, and which
  //       documents' passages went with a message, to which model, and that they stayed local.
  const knowledge = await invoke("trust_timeline", { filter: { category: "knowledge", limit: 200 } });
  assert.ok(knowledge.some((e) => e.kind === "vault.import"));
  const sent = knowledge.find((e) => e.kind === "vault.passages" && (e.detail.documents ?? []).includes("glacier-report"));
  assert.ok(sent, "the passages sent with a question are recorded with their document");
  assert.equal(sent.provider, "E2E scripted provider");
  assert.equal(sent.left_device, false, "the scripted model runs on this computer");
  const all = JSON.stringify(await invoke("trust_timeline", { filter: { limit: 200 } }));
  assert.equal(all.includes("40000 euros"), false, "no document text in the activity log");
  assert.equal(all.includes("green tea"), false, "no message text in the activity log");
  // In the page: filter to the Knowledge Vault and open an event's details.
  await (await find(By.css('nav[aria-label="Main"] button[aria-label="Trust Center"]'))).click();
  const kind = await find(By.css('select[aria-label="Activity type"]'));
  await driver.executeScript("arguments[0].value = 'knowledge'; arguments[0].dispatchEvent(new Event('change', { bubbles: true }));", kind);
  await waitText("passages from glacier-report went with a message", 10000);
  await driver.executeScript("document.querySelector('[data-trust-timeline]').scrollIntoView({ block: 'start' })");
  await shot("25b-trust-timeline");

  // Leave one memory for the restart phase, and suggestions on again.
  await invoke("memory_create", { projectId: null, kind: "preference", content: "Prefers the window seat on long trains", pinned: false });
  const s = await invoke("settings_get");
  await invoke("settings_update", { settings: { ...s, memory: { ...s.memory, atlas_may_propose: true } } });
});

test("specialists: a mission runs in order, Atlas consults one in a conversation, cancel, Trust Center", async () => {
  const openPage = async () => {
    await (await find(By.css('nav[aria-label="Main"] button[aria-label="Specialists"]'))).click();
    await find(By.css("[data-specialists] [data-team]"));
  };
  await openPage();
  // 1. The owner starts a team (Planner, then Project Coordinator) from the page.
  const team = await find(By.css("#mission-team"));
  await driver.executeScript("arguments[0].value = 'plan_with_projects'; arguments[0].dispatchEvent(new Event('change', { bubbles: true }));", team);
  await (await find(By.css("#mission-objective"))).sendKeys("Plan the garden renovation for spring");
  await shot("26-specialists");
  await click("Start mission");
  const done = 'li[data-mission="Plan the garden renovation for spring"][data-mission-status="completed"]';
  await find(By.css(done), 30000);
  // 2. Each specialist's result is shown; the second built on the first (results passed forward).
  await waitText("Planner finished its part.", 10000);
  await waitText("Project Coordinator finished its part.", 10000);
  await waitText("built on the earlier result", 10000);
  const [m] = (await invoke("specialists_overview")).missions.filter((x) => x.title.startsWith("Plan the garden"));
  assert.deepEqual(m.steps.map((x) => [x.specialist_id, x.status]), [["planner", "completed"], ["project_coordinator", "completed"]]);
  assert.equal(m.steps[0].provider, "E2E scripted provider");
  await driver.executeScript(`document.querySelector(${JSON.stringify(done)}).scrollIntoView({ block: "start" })`);
  await shot("26b-mission-result");

  // 3. Atlas brings in a specialist itself during a conversation and reports the result.
  await go("2");
  await driver.actions().keyDown(Key.CONTROL).sendKeys("n").keyUp(Key.CONTROL).perform();
  await driver.sleep(300);
  await send("Ask your specialists to plan the move to the new office.");
  await waitText("Planner finished its part.", 30000);
  await waitIdle();
  const fromChat = (await invoke("specialists_overview")).missions.find((x) => x.origin === "atlas");
  assert.ok(fromChat && fromChat.status === "completed" && fromChat.conversation_id, JSON.stringify(fromChat));

  // 4. A mission can be cancelled while a specialist is working.
  const slow = await invoke("specialist_mission_start", { objective: "Research slowly the history of trams", specialists: ["researcher", "writer"], projectId: null, forgeProjectId: null });
  assert.ok(!slow.__error, JSON.stringify(slow));
  await openPage();
  const running = `li[data-mission="${slow.title}"]`;
  await find(By.css(`${running}[data-mission-status="running"] [data-step="researcher"][data-step-status="running"]`), 15000);
  await driver.executeScript(`[...document.querySelectorAll(${JSON.stringify(running + " button")})].find((b) => b.textContent.includes("Cancel")).click()`);
  await find(By.css(`${running}[data-mission-status="cancelled"]`), 15000);
  const cancelled = (await invoke("specialists_overview")).missions.find((x) => x.id === slow.id);
  assert.deepEqual(cancelled.steps.map((x) => x.status), ["cancelled", "cancelled"], "the running specialist was cancelled, not failed");
  assert.equal(cancelled.steps[1].started_at, null, "the writer never started");

  // 5. A switched-off specialist cannot be used, by the owner or by Atlas.
  await invoke("specialist_set_enabled", { id: "writer", enabled: false });
  const refused = await invoke("specialist_mission_start", { objective: "Write a short note", specialists: ["writer"], projectId: null, forgeProjectId: null });
  assert.ok(refused.__error, "a switched-off specialist is refused");
  await invoke("specialist_set_enabled", { id: "writer", enabled: true });

  // 6. Every specialist step is in the Trust Center, without content.
  const events = await invoke("trust_timeline", { filter: { category: "specialists", limit: 200 } });
  for (const k of ["specialist.mission_started", "specialist.invoked", "specialist.completed", "specialist.cancelled", "specialist.toggled"]) assert.ok(events.some((e) => e.kind === k), k);
  assert.equal(JSON.stringify(events).includes("garden renovation"), false, "no objective text in the activity log");
  await (await find(By.css('nav[aria-label="Main"] button[aria-label="Trust Center"]'))).click();
  const kind = await find(By.css('select[aria-label="Activity type"]'));
  await driver.executeScript("arguments[0].value = 'specialists'; arguments[0].dispatchEvent(new Event('change', { bubbles: true }));", kind);
  await waitText("Planner completed", 10000);
});

/** A small ASCII STL (a wedge), a real format the 3D preview supports. */
const WEDGE_STL = `solid wedge
${[
  [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
  [[0, 0, 0], [0, 1, 0], [0, 0, 1]],
  [[0, 0, 0], [0, 0, 1], [1, 0, 0]],
  [[1, 0, 0], [0, 0, 1], [0, 1, 0]],
]
  .map((t) => `facet normal 0 0 0\n outer loop\n${t.map((v) => `  vertex ${v.join(" ")}`).join("\n")}\n endloop\nendfacet`)
  .join("\n")}
endsolid wedge
`;
// 16x16 PNG (solid cyan), a real image file for an image card.
const TINY_PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAFklEQVR4nGPQOPGMJMQwqmFUw/DVAAAfMdYQqavaOAAAAABJRU5ErkJggg==", "base64");

/** The Workshop's rail entry (scrolled into view first: the rail scrolls on short windows). */
async function openWorkshop() {
  const b = await find(By.css('nav[aria-label="Main"] button[aria-label="Spatial Workshop"]'));
  await driver.executeScript("arguments[0].scrollIntoView({ block: 'center' })", b);
  await b.click();
}

test("Spatial Workshop: real project records and workspace files as cards, layouts that never move files, real activity states, 3D preview, the floating orb, and hand tracking that stays off until asked", async () => {
  // Real data: a project with records, and files in the workspace.
  const demo = path.join(workspaceDir(), "workshop-demo");
  fs.mkdirSync(demo, { recursive: true });
  fs.writeFileSync(path.join(demo, "bracket.stl"), WEDGE_STL);
  fs.writeFileSync(path.join(demo, "notes.md"), "# Bracket\n\nPrint in PETG, 40% infill.\n");
  fs.writeFileSync(path.join(demo, "sketch.png"), TINY_PNG);
  const stlBefore = fs.statSync(path.join(demo, "bracket.stl"));
  const project = await invoke("project_create", { name: "Bench bracket", description: "A printed bracket for the workbench", instructions: "" });
  assert.ok(!project.__error, JSON.stringify(project));
  for (const [kind, title] of [
    ["goal", "Hold the soldering iron securely"],
    ["requirement", "Fits a 20 mm rail"],
    ["milestone", "First print tested"],
    ["decision", "PETG rather than PLA"],
  ]) {
    const item = await invoke("project_item_add", { projectId: project.id, kind, title, body: null, dueDate: null });
    assert.ok(!item.__error, JSON.stringify(item));
  }

  // Off by default: the orb, hand tracking and the camera.
  const s0 = await invoke("settings_get");
  assert.equal(s0.workshop.enabled, true);
  assert.equal(s0.workshop.orb_enabled, false);
  assert.equal(s0.workshop.hand_tracking.enabled, false);
  await driver.executeScript("window.__cameraRequests = 0; const md = navigator.mediaDevices; if (md && md.getUserMedia) { const orig = md.getUserMedia.bind(md); md.getUserMedia = (c) => { window.__cameraRequests++; return orig(c); }; }");

  await openWorkshop();
  await find(By.css("[data-testid=workshop-visualizer]"));
  // Earlier tests can leave a reply being read aloud: the state shows it (SPEAKING) until playback ends.
  // Esc stops speech, as everywhere in the app; then nothing is happening.
  if ((await textOf("[data-testid=workshop-state]")) === "SPEAKING") await driver.actions().sendKeys(Key.ESCAPE).perform();
  await driver.wait(async () => (await textOf("[data-testid=workshop-state]")) === "IDLE", 30000).catch(async () => {
    // Real activity left by an earlier test: say what it is (the chip's tooltip names the source).
    const title = await driver.executeScript("return document.querySelector('[data-testid=workshop-state]')?.title");
    throw new Error(`Workshop not idle: ${await textOf("[data-testid=workshop-state]")} (${title})`);
  });
  // The canvas starts on the workspace folder (the projects panel is hidden on narrow windows; the picker is not).
  await driver.wait(async () => (await driver.executeScript("return document.getElementById('workshop-scope')?.value")) === "workspace", 10000, "workspace canvas");
  await shot("40-workshop-idle");

  // A project's records become cards around the core.
  const scope = await find(By.id("workshop-scope"));
  await driver.executeScript(`arguments[0].value = 'project:${project.id}'; arguments[0].dispatchEvent(new Event('change', { bubbles: true }));`, scope);
  await waitText("Hold the soldering iron securely");
  await waitText("PETG rather than PLA");

  // Place workspace files on the project's canvas (they are not moved or copied).
  await click("Add from workspace");
  await click("workshop-demo");
  for (const name of ["bracket.stl", "sketch.png", "notes.md"]) {
    const row = await find(By.xpath(`//li[.//span[normalize-space()=${JSON.stringify(name)}]]//button[normalize-space()='Place']`));
    await row.click();
    await driver.sleep(150);
  }
  await driver.actions().sendKeys(Key.ESCAPE).perform();
  await find(By.css('[data-card="file:workshop-demo/bracket.stl"]'));
  await click("Fit");
  await shot("41-workshop-project-cards");

  // Moving a card changes only the layout: the file is untouched.
  const card = await find(By.css('[data-card="file:workshop-demo/bracket.stl"]'));
  await card.click();
  // The layout is saved shortly after the last change: wait for the placed card to be in it, then move it.
  const savedCard = async () => (await invoke("workshop_layout", { scope: `project:${project.id}` })).cards.find((c) => c.key === "file:workshop-demo/bracket.stl");
  let before;
  await driver.wait(async () => (before = await savedCard()) !== undefined, 10000, "placed card saved");
  await driver.sleep(700); // let any pending save (Fit) land before taking the reference position
  before = await savedCard();
  await card.sendKeys(Key.SHIFT, Key.ARROW_RIGHT, Key.ARROW_RIGHT, Key.NULL);
  let after;
  await driver.wait(async () => (after = await savedCard()) !== undefined && after.x > before.x, 10000).catch(() => {});
  assert.ok(after && after.x > before.x, `card moved in the saved layout (${before.x} -> ${after?.x})`);
  const stlAfter = fs.statSync(path.join(demo, "bracket.stl"));
  assert.equal(stlAfter.mtimeMs, stlBefore.mtimeMs, "the file itself was not changed");
  assert.ok(fs.existsSync(path.join(demo, "bracket.stl")), "the file was not moved");

  // Putting a card aside is undoable and never deletes anything.
  const note = await find(By.css('[data-card="file:workshop-demo/notes.md"]'));
  await note.sendKeys(Key.DELETE);
  await waitText("Put aside: notes.md");
  assert.ok(await gone('[data-card="file:workshop-demo/notes.md"]'));
  assert.ok(fs.existsSync(path.join(demo, "notes.md")), "putting aside did not delete the file");
  // The notice's Undo (sonner animates it in; press it once it is there).
  const undo = await find(By.xpath("//li[@data-sonner-toast][contains(., 'Put aside: notes.md')]//button[normalize-space()='Undo']"));
  await driver.executeScript("arguments[0].click()", undo);
  await find(By.css('[data-card="file:workshop-demo/notes.md"]'));

  // A real 3D preview of the STL (or an honest message where WebGL is unavailable).
  await (await find(By.css('[data-card="file:workshop-demo/bracket.stl"]'))).sendKeys(Key.ENTER);
  await find(By.css("[data-testid=model-viewer]"));
  await driver.wait(async () => /triangles|needs WebGL/.test(await pageText()), 15000, "model parsed or WebGL reported");
  await driver.actions().sendKeys("r").perform();
  await shot("42-workshop-3d-preview");
  await click("Close");

  // Layouts survive leaving and coming back.
  await go("1");
  await openWorkshop();
  await find(By.css('[data-card="file:workshop-demo/bracket.stl"]'));

  // The floating orb: its own window, on only when asked, showing what the main window relays.
  const main = await driver.getWindowHandle();
  await click("Orb");
  await driver.wait(async () => (await invoke("settings_get")).workshop.orb_enabled === true, 5000, "orb setting saved");
  await driver.wait(async () => (await driver.getAllWindowHandles()).length > 1, 8000, "orb window opened");
  const orb = (await driver.getAllWindowHandles()).find((h) => h !== main);
  const orbLabel = async (text) => {
    await driver.switchTo().window(orb);
    try {
      await driver.wait(async () => (await driver.executeScript("return document.getElementById('label')?.textContent")) === text, 10000, `orb shows ${text}`);
    } finally {
      await driver.switchTo().window(main);
    }
  };
  await orbLabel("ATLAS");
  await driver.switchTo().window(orb);
  await shot("44-orb-at-rest");
  await driver.switchTo().window(main);

  // Real activity: a write waiting for approval shows WAITING FOR APPROVAL in the Workshop and on the
  // orb; neither can decide it.
  await go("2");
  await driver.actions().keyDown(Key.CONTROL).sendKeys("n").keyUp(Key.CONTROL).perform();
  await send("create a note again");
  await waitText("Approval needed", 20000);
  await openWorkshop();
  await driver.wait(async () => (await textOf("[data-testid=workshop-state]")) === "WAITING FOR APPROVAL", 10000, "approval state");
  await find(By.css("[data-testid=workshop-approval]"));
  assert.equal(await driver.executeScript(`return [...document.querySelectorAll("[data-testid=workshop] button")].some((b) => /^(Approve|Allow)/.test(b.textContent.trim()))`), false, "the Workshop has no approve button of its own");
  await shot("43-workshop-waiting-for-approval");
  await orbLabel("WAITING FOR APPROVAL");
  await driver.switchTo().window(orb);
  assert.equal(await driver.executeScript("return [...document.querySelectorAll('button')].map((b) => b.getAttribute('aria-label')).join(',')"), "Open ATLAS,Hide the orb", "the orb offers only open and hide");
  await shot("45-orb-waiting-for-approval");
  await driver.switchTo().window(main);
  await click("Decline");
  await driver.wait(async () => (await textOf("[data-testid=workshop-state]")) !== "WAITING FOR APPROVAL", 20000, "approval cleared");
  await waitIdle();
  await click("Orb");
  await driver.wait(async () => (await driver.getAllWindowHandles()).length === 1, 8000, "orb window closed");

  // Hand tracking: off until enabled, then still no camera until Start camera is pressed.
  const hint = await find(xpText("button", "Hand tracking: off"));
  assert.ok(hint);
  const s1 = await invoke("settings_get");
  await invoke("settings_update", { settings: { ...s1, workshop: { ...s1.workshop, hand_tracking: { ...s1.workshop.hand_tracking, enabled: true } } } });
  // The enabled button (EXPERIMENTAL), once the setting has reached the page.
  const start = await find(By.xpath("//header//button[@aria-pressed][contains(., 'Hand tracking')][contains(., 'EXPERIMENTAL')]"));
  await start.click();
  await find(By.css("[data-testid=hand-tracking]"));
  await waitText("nothing is recorded or sent");
  assert.ok(await gone("[data-testid=camera-on]"), "no camera indicator before consent");
  assert.equal(await driver.executeScript("return window.__cameraRequests"), 0, "the camera was never requested");
  await shot("46-workshop-hand-tracking-consent");
  await click("Cancel");
  assert.ok(await gone("[data-testid=hand-tracking]"));
  await invoke("settings_update", { settings: { ...(await invoke("settings_get")), workshop: s0.workshop } });

  // Deleting the project forgets its layout (presentation data only).
  await invoke("project_delete", { id: project.id });
  const forgotten = await invoke("workshop_layout", { scope: `project:${project.id}` });
  assert.ok(forgotten.__error || forgotten.cards.length === 0, JSON.stringify(forgotten));
  assert.ok(fs.existsSync(path.join(demo, "bracket.stl")), "deleting the project left the files alone");
});

// Must stay the last test: it leaves Atlas mid-work for the restart phase (tests/e2e/restart.e2e.mjs),
// which relaunches the same app on the same data folder.
test("before closing: a reply in progress and a Focus session on a task (checked after the restart)", async () => {
  const dir = process.env.ATLAS_DATA_DIR;
  assert.ok(dir, "run.sh sets the data folder");
  await invoke("focus_stop"); // independent of earlier tests
  const todo = await invoke("todo_create", { task: { title: "Prepare the slides" } });
  await invoke("notifications_clear");
  await invoke("notification_test").catch(() => {});
  await go("2");
  await driver.actions().keyDown(Key.CONTROL).sendKeys("n").keyUp(Key.CONTROL).perform();
  await driver.sleep(300);
  // A run waiting for approval to write a file: real tool-using work in progress when Atlas closes.
  const note = path.join(workspaceDir(), "e2e", "hello.md");
  const noteBefore = fs.statSync(note).mtimeMs;
  await send("create a note before closing");
  await waitText("Approval needed", 20000);
  const running = (await invoke("tasks_list", { limit: 10 })).find((t) => t.request.includes("before closing"));
  assert.ok(running && !["completed", "failed", "cancelled", "interrupted"].includes(running.status), JSON.stringify(running));
  const f = await invoke("focus_start", { minutes: 15, todoId: todo.id, label: "" });
  assert.ok(!f.__error, JSON.stringify(f));
  // A specialist mission still working when Atlas closes.
  const mission = await invoke("specialist_mission_start", { objective: "Research slowly the canals of the city", specialists: ["researcher"], projectId: null, forgeProjectId: null });
  assert.ok(!mission.__error, JSON.stringify(mission));
  const kept = (await invoke("notifications_list", { limit: 50 })).items.map((n) => n.id);
  fs.writeFileSync(path.join(dir, "..", "e2e-handoff.json"), JSON.stringify({ todo: todo.id, task: running.id, conversation: running.conversation_id, focus: f.id, kept, note, noteBefore, mission: mission.id }));
  // Atlas is closed right after this test; on the next start it behaves as if two hours passed.
  fs.writeFileSync(path.join(dir, "e2e-away-minutes"), "120");
});
