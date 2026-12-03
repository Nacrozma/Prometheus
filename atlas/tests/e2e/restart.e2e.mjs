// Restart phase of the end-to-end suite: relaunches the same desktop app on the same data folder
// that tests/e2e/app.e2e.mjs left behind (a reply in progress, a Focus session on a task), as if
// Atlas had been closed for two hours. The two hours are the only stand-in: the previous run left
// `e2e-away-minutes` in the data folder, and the e2e build alone moves the recorded "last active"
// time (and the running Focus session) back by that much before start-up. Everything after that is
// the real start-up path: task recovery, the recap, the Focus session finishing, persistence.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { Builder, By, until } from "selenium-webdriver";

const APP = path.resolve(process.platform === "win32" ? "target/debug/atlas-desktop.exe" : "target/debug/atlas-desktop");
const SHOTS = process.env.ATLAS_SCREENSHOTS;
const DIR = process.env.ATLAS_DATA_DIR;
let driver;

const invoke = (cmd, args = {}) =>
  driver.executeAsyncScript(
    "const [c, a, done] = arguments; window.__TAURI_INTERNALS__.invoke(c, a).then(done, (e) => done({ __error: e }));",
    cmd,
    args,
  );
const find = (locator, ms = 15000) => driver.wait(until.elementLocated(locator), ms);
const gone = (selector) => driver.executeScript(`return document.querySelector(${JSON.stringify(selector)}) === null`);
const pageText = () => driver.executeScript("return document.body.innerText");
async function shot(name) {
  if (!SHOTS) return;
  await driver.sleep(400);
  fs.mkdirSync(SHOTS, { recursive: true });
  fs.writeFileSync(path.join(SHOTS, `${name}.png`), await driver.takeScreenshot(), "base64");
}
async function go(key) {
  const { Key } = await import("selenium-webdriver");
  await driver.actions().keyDown(Key.CONTROL).sendKeys(key).keyUp(Key.CONTROL).perform();
  await driver.sleep(250);
}
/** A reply in progress shows a Stop button (the Focus bar's own Stop is not one). */
const replyRunning = () =>
  driver.executeScript(`return [...document.querySelectorAll("button")].some((b) => !b.closest("[data-focus-bar]") && !b.textContent.includes("Stop focus") && b.textContent.replace(/\\s+/g, " ").includes("Stop"))`);

before(async () => {
  assert.ok(DIR, "run.sh sets the data folder");
  driver = await new Builder()
    .usingServer("http://127.0.0.1:4444/")
    .withCapabilities({
      browserName: "wry",
      "tauri:options": process.platform === "win32" ? { application: APP, webviewOptions: {} } : { application: APP },
    })
    .build();
});

after(async () => {
  await driver?.quit();
});

test("after two hours closed: the interrupted run is listed, not resumed; the Focus session finished on time; the recap opens what was interrupted; data survived", async () => {
  const handoff = JSON.parse(fs.readFileSync(path.join(DIR, "..", "e2e-handoff.json"), "utf8"));

  // Atlas opens to its main view: the introduction played once, on the first launch.
  await find(By.css('nav[aria-label="Main"]'), 30000);
  assert.equal(await gone("[data-first-launch='first']"), true, "no first-launch introduction on a restart");
  await driver.wait(() => gone("[data-first-launch]"), 8000, "the everyday start-up ended");
  assert.equal(fs.existsSync(path.join(DIR, "e2e-away-minutes")), false, "the stand-in is used once");

  // The run that was waiting for approval when Atlas closed is marked interrupted; its approval
  // lapsed and the file was never written.
  const task = (await invoke("tasks_list", { limit: 50 })).find((t) => t.id === handoff.task);
  assert.equal(task?.status, "interrupted", JSON.stringify(task));
  assert.equal(fs.statSync(handoff.note).mtimeMs, handoff.noteBefore, "the approved-only write never happened");

  // The Focus session ran out while Atlas was closed: it completes at its planned end, with a summary.
  await driver.wait(async () => (await invoke("focus_status")).active === null, 15000, "the session completed");
  // Found by id: history is ordered by start time, and this session's start was moved back two hours.
  const last = (await invoke("focus_status")).history.find((h) => h.id === handoff.focus);
  assert.ok(last, "the session is in the history");
  assert.equal(last.outcome, "completed");
  assert.equal(Math.round((Date.parse(last.ended_at) - Date.parse(last.started_at)) / 60000), 15, "the 15 minutes set, not the time Atlas was closed");
  assert.equal(last.todo_title, "Prepare the slides");
  await driver.wait(async () => (await invoke("notifications_list", { limit: 50 })).items.some((n) => n.category === "focus"), 15000, "focus summary raised");
  const items = (await invoke("notifications_list", { limit: 50 })).items;
  const summary = items.filter((n) => n.category === "focus");
  assert.equal(summary.length, 1, "one summary, not repeated");
  assert.equal(summary[0].title, "Focus session finished: Prepare the slides");
  assert.match(summary[0].detail, /^15 minutes of focus\./);
  // Notifications from before the restart are all still there, none held.
  const ids = new Set(items.map((n) => n.id));
  for (const id of handoff.kept) assert.ok(ids.has(id), `notification ${id} kept across the restart`);
  assert.ok(items.every((n) => !n.held));
  // The task list survived.
  const todos = await invoke("todos_list", { filter: { view: "all" } });
  assert.ok(!todos.__error, JSON.stringify(todos));
  assert.ok(todos.some((t) => t.id === handoff.todo), "the to-do survived the restart");

  // The Knowledge Vault survived: documents still indexed, searchable with their page, and the
  // citations stored with an earlier answer still point at the document.
  const vdocs = (await invoke("vault_list", { filter: { library: { kind: "all" } } })).documents;
  assert.equal(vdocs.find((d) => d.title === "glacier-report")?.status, "indexed", JSON.stringify(vdocs.map((d) => [d.title, d.status])));
  const vhit = await invoke("vault_search", { query: "glacier survey costs", library: { kind: "all" } });
  assert.equal(vhit[0]?.page, 2);
  let cited = false;
  for (const c of await invoke("conversations_list", { limit: 30 })) {
    const srcs = Object.values(await invoke("vault_conversation_sources", { conversationId: c.id })).flat();
    if (srcs.some((x) => x.title === "glacier-report" && x.page === 2 && x.document_id)) cited = true;
  }
  assert.ok(cited, "a stored citation still resolves to its document after the restart");

  // Memory and the activity record survived too.
  // Specialist missions: history kept; the one working at close is interrupted, not resumed.
  const sp = await invoke("specialists_overview");
  assert.ok(sp.missions.some((x) => x.title.startsWith("Plan the garden") && x.status === "completed"), "mission history survived");
  const cut = sp.missions.find((x) => x.id === handoff.mission);
  assert.equal(cut.status, "interrupted", JSON.stringify(cut));
  assert.ok(cut.steps.every((x) => x.status !== "running"));
  const mems = await invoke("memories_list", { scope: "all" });
  assert.ok(mems.some((m) => m.content === "Prefers the window seat on long trains" && m.status === "active"), "memories persist");
  const act = await invoke("trust_timeline", { filter: { limit: 200 } });
  for (const k of ["memory.deleted", "approval.decided", "vault.passages", "provider.request"]) assert.ok(act.some((e) => e.kind === k), `${k} survived the restart`);

  // The recap: built from what was recorded. The interrupted reply is listed with Open.
  const r = await invoke("recap_get");
  assert.ok(r && !r.empty, JSON.stringify(r));
  assert.ok(r.interrupted.some(([id]) => id === handoff.task), JSON.stringify(r.interrupted));
  await go("1");
  const card = await find(By.css("[data-recap]"));
  assert.match(await card.getText(), /While you were away/);
  const interrupted = await find(By.css("[data-recap-interrupted]"));
  const reqs = await driver.executeScript(`return [...document.querySelectorAll("[data-recap-request]")].map((e) => ({ text: e.textContent.trim(), width: e.getBoundingClientRect().width }))`);
  assert.ok(reqs.some((r) => r.text.includes("create a note before closing") && r.width > 40), JSON.stringify(reqs));
  assert.match(await interrupted.getText(), /Nothing was resumed/);
  await shot("22-recap");

  // Open takes the owner to the conversation. It does not run anything.
  await (await interrupted.findElement(By.xpath(".//button[normalize-space()='Open']"))).click();
  await find(By.id("composer"));
  await driver.wait(async () => (await pageText()).includes("create a note before closing"), 10000, "the interrupted conversation is open");
  await driver.sleep(3000);
  assert.equal(await replyRunning(), false, "opening it did not resume the reply");
  const after = (await invoke("tasks_list", { limit: 50 })).find((t) => t.id === handoff.task);
  assert.equal(after.status, "interrupted", "still interrupted: only the owner can start it again");
  assert.equal(fs.statSync(handoff.note).mtimeMs, handoff.noteBefore, "opening it wrote nothing");
  assert.deepEqual(await invoke("approvals_pending"), [], "the lapsed approval did not come back");

  // Dismissed, the recap is gone, and it stays gone.
  await go("1");
  await (await find(By.css('button[aria-label="Dismiss the recap"]'))).click();
  await driver.wait(() => gone("[data-recap]"), 5000);
  assert.equal(await invoke("recap_get"), null);
  await go("2");
  await go("1");
  await driver.sleep(500);
  assert.equal(await gone("[data-recap]"), true, "not shown again after dismissing");
});
