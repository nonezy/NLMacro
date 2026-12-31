// Discord UI test. All addresses are fictional and the entire host bridge is a stub.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

async function verify(browser, data) {
  const page = await browser.newPage({viewport: {width: 1024, height: 850}, reducedMotion: "reduce"});
  page.setDefaultTimeout(4500);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route(/^https?:/, route => { errors.push("external request"); return route.abort(); });
  await page.addInitScript(() => {
    window.messages = [];
    window.webkit = {messageHandlers: {nlmacro: {postMessage: raw => window.messages.push(JSON.parse(raw))}}};
  });
  const primary = "https://example.invalid/fake-primary", secondary = "https://example.invalid/fake-secondary";
  const privateLink = "https://example.invalid/fake-server", legacy = "[EVENT] Glitched, sand_storm";
  const setup = {...data.settings, webhook_url: primary, private_server: privateLink,
                 biome_filter_1: legacy, biome_role_1: "123456789012345678"};
  const init = settings => page.evaluate(payload => window.receive(payload), {...data, settings});
  const body = page.locator("#bodyNL");
  const fold = id => body.locator('[data-fold="discord-' + id + '"]');
  const expand = id => fold(id).locator(":scope > summary").click();
  const addr = i => body.locator('[data-secret="' + i + '"]');
  const control = key => body.locator('[data-season="' + key + '"]');
  const action = async name => {
    await body.locator('[data-act="' + name + '"]').click();
    return page.evaluate(() => window.messages.at(-1));
  };
  await page.goto(pathToFileURL(path.resolve("ui/index.html")).href);
  await init(setup);
  await page.locator('nav [data-page="Уведомления"]').click();
  assert.match(await body.locator(".dev-note").innerText(), /В разработке.*два вебхука/);
  assert.equal(await addr(0).isVisible(), true);
  assert.equal(await addr(1).isVisible(), true);
  assert.equal(await addr(2).isVisible(), true);
  assert.equal(await body.locator("details[open]").count(), 0);
  for (const i of [0, 1, 2]) assert.equal(await addr(i).getAttribute("type"), "password");
  const first = await action("test0");
  assert.equal(first.action, "test");
  assert.equal(first.number, 1);
  await addr(1).fill(secondary);
  const second = await action("test1");
  assert.equal(second.action, "test");
  assert.equal(second.number, 2);
  assert.equal(second.settings.webhook_url, primary);
  assert.equal(second.settings.webhook_url_2, secondary);
  assert.equal(second.settings.private_server, privateLink);
  if (data.stage < 4) {
    assert.equal(await control("notify_times").count(), 0);
    assert.deepEqual(errors, []);
    return page.close();
  }
  assert.equal(await body.locator("[data-alert-biome], [data-season^=biome_role]").count(), 0);
  assert.equal(await fold("secondary").count(), 0);
  const share = control("second_webhook_link");
  assert.equal(await share.isChecked(), false);
  await share.check();
  await expand("options");
  assert.doesNotMatch(await body.innerText(), /example\.invalid/);
  for (const key of ["notify_unknown", "notify_times", "notify_connection", "local_biome_images"])
    await control(key).check();
  await body.locator('[data-key="Отправлять в Discord"]').check();
  const save = await action("save");
  assert.equal(save.action, "save");
  assert.equal(save.settings.discord, true);
  assert.equal(save.settings.second_webhook_link, true);
  assert.ok(save.settings.notify_unknown && save.settings.notify_times &&
            save.settings.local_biome_images && save.settings.notify_connection);
  await page.selectOption(".langNL select", "English");
  assert.match(await body.locator(".dev-note").innerText(), /In development.*Dual webhook/);
  assert.equal(await share.isChecked(), true);
  assert.match(await body.innerText(), /Include the private server link in the second webhook/);
  assert.match(await fold("options").innerText(), /Include timing in messages/);
  for (const width of [1024, 724, 420]) {
    await page.setViewportSize({width, height: 850});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "overflow " + width);
  }
  await addr(1).fill(secondary + "-new");
  assert.equal(await share.isChecked(), false);
  await share.check();
  await addr(1).fill("");
  const clear = (await action("save")).settings;
  assert.equal(clear.webhook_url_2, "");
  assert.equal(clear.webhook_url, primary);
  assert.equal(clear.private_server, privateLink);
  assert.equal(clear.second_webhook_link, false);
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const fixtures = JSON.parse(execFileSync("python3", ["-c", [
    "import desktop_config, desktop_environment as de, season, json",
    "from event_actions import HEAVENLY_BATCH, LUCKY_FP",
    "from plan_catalog import catalog",
    "desktop = dict(modes=de.DESKTOP_MODES, session='X11', background='XTEST', backends={})",
    "print(json.dumps([dict(settings=desktop_config.DEFAULTS, desktop=desktop, beta=season.BETA, stage=n,",
    "  features=list(season.allowed(n)), catalog=catalog(), rewards=[],",
    "  heavenly_order=dict(count=HEAVENLY_BATCH, unit=LUCKY_FP)) for n in (2, 4, 6)]))",
  ].join("\n")]));
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM || "/usr/bin/chromium"});
  try {
    for (const fixture of fixtures) await verify(browser, fixture);
    console.log("Discord · two webhooks, link opt-in, privacy and bilingual layout OK");
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
