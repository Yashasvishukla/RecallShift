// Optional JSDOM component smoke test. Requires jsdom@21.1.2.
const { JSDOM } = require("jsdom"),
  assert = require("node:assert/strict"),
  fs = require("fs");
const { window: w } = new JSDOM(
  fs
    .readFileSync("../design/RecallShift.html", "utf8")
    .replace(/<style>[\s\S]*?<\/style>/, ""),
  { runScripts: "outside-only" },
);
const q = (s) => w.document.querySelector(s),
  all = (s) => Array.from(w.document.querySelectorAll(s)),
  wait = () => new Promise((r) => setTimeout(r, 25));
w.HTMLElement.prototype.scrollIntoView = function () {};
w.HTMLDialogElement.prototype.showModal = function () {
  this.open = true;
};
const hit = async (label) => {
  const el = all("button").find((b) => b.textContent.trim() === label);
  assert.ok(el, label);
  el.click();
  await wait();
};
const select = async (i, id) => {
  const el = all(".picker select")[i];
  el.value = id;
  el.dispatchEvent(new w.Event("change", { bubbles: true }));
  await wait();
};
(async () => {
  w.eval(q("script").textContent);
  await wait();
  assert.equal(q(".count").textContent, "4");
  assert.equal(all(".techgroup").length, 4);
  assert.equal(all(".picker select").length, 2);
  assert.equal(all(".picker:first-child option").length, 3);
  await hit("Expand all");
  assert.ok(all(".citation").length >= 8);
  q(".citation").click();
  await wait();
  assert.ok(q("dialog[open] mark").textContent.includes("Redis"));
  q("dialog").open = false;
  await hit("Collapse all");
  await hit("Workload");
  assert.match(q(".facts").textContent, /Read-heavy/);
  await hit("Trade-offs");
  assert.match(q(".facts").textContent, /Failure/);
  await hit("Settings");
  assert.match(q(".matrix").textContent, /conversation_id/);
  await hit("Practice");
  assert.doesNotMatch(q(".pair-practice").textContent, /online presence/);
  await hit("Reveal comparison");
  assert.match(q(".pair-practice").textContent, /online presence/);
  await hit("Review again");
  while (q(".pair-practice h2").textContent !== "Round complete") {
    await hit("Reveal comparison");
    await hit("Got it");
  }
  await hit("Retry 1");
  await hit("Reveal comparison");
  await hit("Got it");
  await hit("Back to comparison");
  await hit("Technologies");
  const counts = [
    [, 4, 3, 3],
    [4, , 3, 3],
    [3, 3, , 2],
    [3, 3, 2],
  ];
  for (let a = 0; a < 4; a++)
    for (let b = 0; b < 4; b++) {
      if (a === b) continue;
      if (+all(".picker select")[1].value === a) {
        q(".swap").click();
        await wait();
      }
      await select(0, String(a));
      await select(1, String(b));
      assert.equal(+q(".count").textContent, counts[a][b], a + " vs " + b);
      assert.equal(
        all(".headings .sysname")[0].textContent,
        all(".picktitle strong")[0].textContent,
      );
    }
  console.log(
    "Passed all 12 ordered pairs, source highlighting, settings, workload, trade-offs, reveal and selective retry.",
  );
  w.close();
})().catch((e) => {
  console.error(e);
  w.close();
  process.exitCode = 1;
});
