// Offline WebKit message contract. Optional argument points to a baseline UI folder.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require("playwright");

const fixture = JSON.parse(execFileSync("python3", ["-c", `
import desktop_config, desktop_environment as de, season, json, memory_rewards
from event_actions import HEAVENLY_BATCH, LUCKY_FP
from plan_catalog import catalog
env = dict(XDG_CURRENT_DESKTOP="GNOME", XDG_SESSION_TYPE="wayland")
desktop = dict(modes=de.DESKTOP_MODES, session="GNOME · Wayland", background=de.background_server(env),
               backends={name: de.backend_name(env, mode=name) for name in de.DESKTOP_MODES})
print(json.dumps(dict(settings=desktop_config.DEFAULTS, desktop=desktop, catalog=catalog(), beta=season.BETA,
    stage=season.STAGE, features=list(season.allowed()), rewards=memory_rewards.NAMES,
    heavenly_order=dict(count=HEAVENLY_BATCH, unit=LUCKY_FP))))
`]));

function packet(i) {
  return {
    running: true, failed: false, busy: false, background: true, caught: String(20 + i), sold: String(i),
    bag: 6, bagTarget: 25, slots: 2, grail: ["WINDY"], feedback: "Run " + i,
    biome: i % 2 ? "SNOWY" : "WINDY", status: i % 2 ? "Рыбалка" : "Наблюдение",
    aura: i % 2 ? "Origin" : "Starborn",
    clocks: {elapsed: "00:02:" + String(i % 60).padStart(2, "0"), biome: "00:01:07",
      rate: (10 + i / 2).toFixed(1), stop: "00:19:22", grail: "00:57:30",
      board: "00:10:27", memory: "00:32:07", sc: "00:02:24", br: "00:30:07", selector: "00:14:56"},
    counts: {failed: i, points: 100 + i, spent: 6250, unpriced: i + 1, claimed: i + 2, accepted: i + 3, memory: i + 4,
      board: i + 5, uncertain: i + 6},
    logs: Array.from({length: 100}, (_, j) => "Рыбалка · " + (100 + i - j)),
  };
}

async function open(browser, directory, language, baseline = false) {
  const page = await browser.newPage({viewport: {width: 974, height: 850}, reducedMotion: "reduce"});
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route(/^https?:/, route => route.abort());
  await page.addInitScript(() => {
    window.messages = [];
    window.webkit = {messageHandlers: {nlmacro: {postMessage: raw => window.messages.push(JSON.parse(raw))}}};
  });
  await page.goto(pathToFileURL(path.resolve(directory, "index.html")).href);
  await page.evaluate(({data, language, first, baseline}) => {
    data.settings.language = language;
    if (baseline) data.beta = 4;
    window.receive(data);
    window.receive({live: first});
  }, {data: fixture, language, first: packet(0), baseline});
  assert.deepEqual(errors, []);
  return {page, errors};
}

const navigate = (page, name) => page.locator('nav [data-page="' + name + '"]').click();
const receive = (page, data) => page.evaluate(message => window.receive(message), data);
const logs = page => page.locator("#bodyNL [data-log] .log").allTextContents();
const noLog = live => {
  const {logs, ...rest} = live;
  return {live: rest};
};

async function functional(browser, language) {
  const {page, errors} = await open(browser, "ui", language);
  const elements = attr => page.evaluate(key => Object.fromEntries([...document.querySelectorAll(
    "#bodyNL [data-" + key + "]")].map(node => [node.dataset[key], node.textContent])), attr);
  const checkFocus = () => page.evaluate(() => ({
    same: window.focused === document.activeElement,
    attached: window.focused.isConnected,
    open: Boolean(document.querySelector("#bodyNL details[open]")),
    scroll: document.querySelector("#bodyNL").scrollTop,
  }));
  assert.equal(await page.locator("#nlm").getAttribute("lang"), language);
  assert.deepEqual(await logs(page), packet(0).logs.slice(0, 3));
  await page.evaluate(() => {
    const details = document.querySelector("#bodyNL details");
    details.open = true;
    window.focused = details.querySelector("summary");
    window.focused.focus();
    document.querySelector("#bodyNL").scrollTop = 24;
  });
  const original = await checkFocus();
  assert.ok(original.same && original.attached && original.open);
  const update = packet(1);
  await receive(page, noLog(update));
  assert.deepEqual(await checkFocus(), original);
  assert.deepEqual(await logs(page), packet(0).logs.slice(0, 3));
  assert.equal(await page.locator("#notice").textContent(), update.feedback);
  const counters = await elements("live");
  assert.equal(counters.net, String(update.counts.points - update.counts.spent));
  for (const [key, value] of Object.entries(update.counts)) assert.equal(counters[key], String(value), key);
  for (const key of ["aura", "biome", "caught", "sold"]) assert.equal(counters[key], update[key], key);
  assert.equal(counters.status, language === "en" ? "Fishing" : "Рыбалка");
  assert.deepEqual(await elements("clock"), update.clocks);
  const clocks = {...update.clocks, elapsed: "00:02:48", stop: "00:17:45", rate: "41.2", memory: "00:21:09"};
  await receive(page, {clocks});
  assert.deepEqual(await elements("clock"), clocks);
  assert.deepEqual(await elements("live"), counters);
  assert.deepEqual(await checkFocus(), original);

  const changed = {...update, logs: ["Рыбалка · 100", "<i>literal</i>", "line 3", "line 4"]};
  await receive(page, {live: changed});
  assert.deepEqual(await logs(page), changed.logs.slice(0, 3));
  assert.equal(await page.locator("[data-log] i").count(), 0);
  assert.deepEqual(await checkFocus(), original);
  // The tray reports a boolean even when the catch counters are empty.
  await receive(page, noLog({...changed, failed: true, counts: {}, aura: "", status: "Наблюдение"}));
  const reset = await elements("live");
  assert.equal(reset.aura, "—");
  assert.equal(reset.status, language === "en" ? "Monitoring" : "Наблюдение");
  for (const key of Object.keys(update.counts)) assert.equal(reset[key], "0");
  assert.deepEqual(await checkFocus(), original);

  // Catch progress, sale resets, slot counts and telemetry change independently.
  for (const bag of [7, 24, 26, 0, 6]) {
    const part = Math.min(25, bag);
    await receive(page, noLog({...changed, bag, slots: bag === 0 ? null : 1}));
    assert.deepEqual(await checkFocus(), original);
    assert.equal(await page.locator("[data-sale-count]").textContent(), part + " / 25");
    assert.equal(await page.locator("[data-sale-left]").textContent(),
      (language === "en" ? "Catches until sale" : "До продажи осталось") + " · " + (25 - part));
    assert.equal(await page.locator("#bodyNL .bar .on").count(), part);
    assert.equal(await page.locator("[data-board-summary]").textContent(),
      (language === "en" ? "This session · Board " : "За этот сеанс · На доске ") +
      (bag === 0 ? "—" : 1) + (language === "en" ? " of 3" : " из 3"));
  }
  const large = {...changed, performance: "RAM 512 MB", bagTarget: 90, bag: 6};
  await receive(page, noLog(large));
  await page.evaluate(() => {
    window.focused = document.querySelector("[data-sale-count]").parentElement;
    window.focused.focus();
  });
  const button = await checkFocus();
  for (const bag of [20, 84, 0]) {
    await receive(page, noLog({...large, bag, performance: "RAM " + bag + " MB"}));
    assert.deepEqual(await checkFocus(), button);
    assert.deepEqual(await page.locator("#bodyNL .bar span").evaluateAll(nodes =>
      nodes.map(n => Number(n.style.flexGrow))), [bag, 90 - bag]);
    assert.equal((await elements("live")).performance, "RAM " + bag + " MB");
    assert.equal(await page.locator("[data-sale-count]").textContent(), bag + " / 90");
  }

  // The structural fallback must still carry over the previous log and the expanded details.
  const structural = {...changed, slots: 3, bag: 7, grail: [], clocks: {...changed.clocks}};
  delete structural.clocks.stop;
  await receive(page, noLog(structural));
  assert.equal(await page.locator("#bodyNL .bar .on").count(), 7);
  assert.equal(await page.locator("#bodyNL details[open]").count(), 1);
  assert.equal(await page.locator("#bodyNL [data-clock=stop], #bodyNL [data-clock=grail]").count(), 0);
  assert.deepEqual(await logs(page), changed.logs.slice(0, 3));

  await navigate(page, "Журнал");
  assert.deepEqual(await logs(page), changed.logs);
  const replacement = {...structural, logs: [...changed.logs]};
  replacement.logs[1] = "same head · changed second";
  replacement.logs[3] = "same head · changed last";
  await receive(page, {live: replacement});
  assert.deepEqual(await logs(page), replacement.logs);
  await receive(page, noLog({...replacement, feedback: "Visible update"}));
  assert.deepEqual(await logs(page), replacement.logs);
  assert.equal(await page.locator("#notice").textContent(), "Visible update");
  for (const entries of [[], ["one"], packet(42).logs, ["a", "b"]]) {
    await receive(page, {live: {...structural, logs: entries}});
    assert.deepEqual(await logs(page), entries);
  }
  await navigate(page, "Статистика");
  const stats = {metrics: ["01:02:03", "26", "25.1"], recent: ["WINDY", "SNOWY"],
    rows: [["SNOWY", 3]], runs: 1};
  await receive(page, {stats});
  const metrics = () => page.locator("#bodyNL .stats strong").allTextContents();
  assert.deepEqual(await metrics(), stats.metrics);
  await page.locator("#bodyNL [data-act=analytics]").focus();
  await receive(page, noLog({...structural, feedback: "New value"}));
  assert.deepEqual(await metrics(), stats.metrics);
  assert.equal(await page.evaluate(() => document.activeElement.dataset.act), "analytics");
  await receive(page, {stats: {...stats, metrics: ["01:02:15", "27", "26.0"]}});
  assert.deepEqual(await metrics(), ["01:02:15", "27", "26.0"]);
  await navigate(page, "Сеанс");
  assert.deepEqual(await logs(page), ["a", "b"]);
  await receive(page, noLog({...structural, running: false, busy: true}));
  assert.equal(await page.locator("#run").getAttribute("aria-keyshortcuts"), "F1");
  assert.ok(await page.locator("#launch").isDisabled());
  assert.deepEqual(errors, []);
  await page.close();
  console.log("Functional checks passed · " + language);
}

// Force layout on each delivery to include style and layout work but exclude
// Playwright transport. Observe mutations separately from the timing trials.
async function measure(page, workload, packets) {
  if (workload === "journal") await navigate(page, "Журнал");
  return page.evaluate(({workload, packets}) => {
    const body = document.querySelector("#bodyNL");
    const apply = batch => {
      for (const live of batch) {
        window.receive({live});
        void body.offsetHeight;
      }
    };
    apply(packets.slice(0, 15));
    let focused = body.querySelector("summary");
    if (focused) {
      focused.parentNode.open = true;
      focused.focus();
    }
    const observer = new MutationObserver(() => {});
    observer.observe(body, {childList: true, subtree: true, attributes: true, characterData: true});
    apply(packets);
    const records = observer.takeRecords();
    observer.disconnect();
    const redraws = records.filter(r => r.type === "childList" && r.target === body).length;
    const elementsRemoved = records.reduce((n, r) =>
      n + Array.from(r.removedNodes).reduce((total, node) =>
        total + (node.nodeType === 1 ? 1 + node.querySelectorAll("*").length : 0), 0), 0);
    const retained = focused ? document.activeElement === focused : null;
    const trials = [];
    for (let i = 0; i < 3; i++) {
      const start = performance.now();
      apply(packets);
      trials.push(+(performance.now() - start).toFixed(1));
    }
    return {workload, updates: packets.length, redraws, elementsRemoved, mutations: records.length,
      focusRetained: retained, medianMs: trials.sort((a, b) => a - b)[1], trials};
  }, {workload, packets});
}

async function benchmark(browser, baseline) {
  for (const workload of ["session", "catch", "journal"]) {
    // Beta 4 always required logs, so both versions get the same full snapshots.
    const packets = Array.from({length: 100}, (_, i) => {
      const live = packet(i);
      if (workload === "catch") live.bag = (6 + i) % live.bagTarget;
      return live;
    });
    const results = [];
    const versions = baseline ? [baseline, "ui"] : ["ui"];
    for (const directory of versions) {
      const {page, errors} = await open(browser, directory, "ru", directory === baseline);
      const measured = await measure(page, workload, packets);
      results.push(measured);
      console.log(JSON.stringify({version: directory === baseline ? "Beta 4" : "Beta 6", ...measured}));
      assert.deepEqual(errors, []);
      await page.close();
    }
    const current = results.at(-1);
    assert.equal(current.redraws, 0);
    if (workload !== "journal") assert.equal(current.focusRetained, true);
    if (baseline) assert.ok(current.elementsRemoved < results[0].elementsRemoved);
  }
}

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM || "/usr/bin/chromium"});
  try {
    for (const language of ["ru", "en"]) await functional(browser, language);
    await benchmark(browser, process.argv[2]);
  } finally {
    await browser.close();
  }
})().catch(err => {console.error(err); process.exitCode = 1;});
