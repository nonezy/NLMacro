// Offline regression checks for the Beta 6 shell. The bridge only records messages.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");

const python = process.env.NLMACRO_PYTHON || (process.env.NLMACRO_TEST_RUNTIME
  ? path.join(process.env.NLMACRO_TEST_RUNTIME, "usr/python/bin/python3.12") : "python3");
const fixture = JSON.parse(execFileSync(python, ["-B", "-c", `
import json, os, tempfile
with tempfile.TemporaryDirectory() as home:
    os.environ.update(HOME=home, XDG_CONFIG_HOME=home, XDG_STATE_HOME=home, NLMACRO_LANG="ru")
    import desktop_config, season, memory_rewards
    from event_actions import HEAVENLY_BATCH, LUCKY_FP
    from plan_catalog import catalog
    settings = dict(desktop_config.DEFAULTS, language="ru", sell_every=25, anti_afk_interval=60)
    print(json.dumps(dict(settings=settings, beta=season.BETA, stage=season.STAGE,
        catalog=catalog(), rewards=memory_rewards.NAMES, features=list(season.allowed()),
        heavenly_order=dict(count=HEAVENLY_BATCH, unit=LUCKY_FP),
        profiles={"321":dict(settings, quest_board=True, quest_skip="River Angler")})))
`]));

async function check(browser) {
  const page = await browser.newPage({offline:true, timezoneId:"Europe/Moscow",
    reducedMotion:"reduce", viewport:{width:705, height:760}});
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(3000);
  await page.addInitScript(() => {
    window.messages = [];
    window.webkit = {messageHandlers:{nlmacro:{postMessage: raw => window.messages.push(JSON.parse(raw))}}};
  });
  await page.clock.setFixedTime(new Date("2026-12-28T23:59:00+03:00"));
  await page.goto(pathToFileURL(path.resolve(process.argv[2] || "ui", "index.html")).href);
  const receive = data => page.evaluate(msg => window.receive(msg), data);
  const nav = key => page.locator('nav [data-page="' + key + '"]');
  const body = page.locator("#bodyNL");
  const action = key => body.locator('[data-act="' + key + '"]');
  const focused = field => field.evaluate(el => el === document.activeElement);
  await receive(fixture);
  const partial = {running:false, background:false, busy:false, counts:{}, logs:[], clocks:{}};
  for (const live of [partial, {...partial, feedback:"Ready"}]) {
    await receive({live});
    assert.doesNotMatch(await body.innerText(), /undefined|NaN/);
  }

  const sections = page.locator("#sections"), dialog = page.locator("#sectionDialog");
  await sections.press("Enter");
  assert.ok(await dialog.evaluate(el => el.open && el.contains(document.activeElement)));
  const before = await page.evaluate(() => window.messages.length);
  await page.keyboard.press("F1");
  assert.equal(await page.evaluate(() => window.messages.length), before);
  await page.keyboard.press("Escape");
  await dialog.waitFor({state:"hidden"});
  assert.ok(await focused(sections));
  await sections.click();
  await dialog.locator("#closeSections").click();
  assert.ok(await focused(sections));
  for (const destination of ["Телефон", "Сеанс"]) {
    await sections.click();
    await dialog.locator('[data-jump="' + destination + '"]').click();
    assert.ok(await dialog.isHidden());
    assert.equal(await nav(destination).getAttribute("aria-current"), "page");
    assert.equal(await page.isHidden("#run"), destination === "Телефон");
  }

  // The shortcut leaves the nav scroll position up to the application.
  await body.locator('[data-page="Журнал"]').click();
  for (const [width, language] of [[705], [375,"English"], [908,"Русский"]]) {
    await page.setViewportSize({width, height:760});
    if (language) await page.selectOption("[data-select=language]", language);
    assert.equal(await nav("Журнал").getAttribute("aria-current"), "page");
    await page.waitForFunction(() => {
      const el = document.querySelector("nav [aria-current=page]");
      const r = el.getBoundingClientRect(), menu = el.closest("nav").getBoundingClientRect();
      return r.width > 0 && r.height > 0 && r.left >= Math.max(0, menu.left) - 1 &&
        r.right <= Math.min(innerWidth, menu.right) + 1 && r.top >= Math.max(0, menu.top) - 1 &&
        r.bottom <= Math.min(innerHeight, menu.bottom) + 1;
    });
  }

  // The app stayed open overnight. UTC is still on the previous date.
  await page.clock.setFixedTime(new Date("2026-12-29T00:31:00+03:00"));
  await nav("Статистика").click();
  await receive({stats:{runs:1, metrics:["01:00:00","4","4"], rows:[["WINDY",2]], recent:[]}});
  assert.equal(await body.locator(".stats strong").count(), 3);
  assert.equal(await body.locator("[data-select=filter]").inputValue(), "Сначала частые");
  await page.selectOption("[data-select=period]", "Выбрать даты");
  assert.deepEqual(await page.evaluate(() => window.messages.at(-1)), {
    action:"stats", period:"custom", order:"seen", since:"2026-12-29", until:"2026-12-29"
  });
  assert.equal(await body.locator(".stats strong").count(), 0, "Previous period is stale");
  assert.match(await body.innerText(), /Загружаем статистику/);
  assert.equal(await body.locator("[data-date=from]").inputValue(), "2026-12-29");
  await body.locator("[data-date=from]").fill("2026-12-21");
  await page.selectOption("[data-select=period]", "Сегодня");
  await page.selectOption("[data-select=period]", "Выбрать даты");
  assert.equal(await body.locator("[data-date=from]").inputValue(), "2026-12-21");

  await nav("Профили").click();
  await action("preset0").click();
  const summary = await body.locator(".summary").innerText();
  assert.match(summary, /Наблюдение/);
  assert.doesNotMatch(summary, /25|60|NaN/);
  assert.equal(await action("preset0").getAttribute("aria-pressed"), "true");
  assert.match(await body.locator(".profile-info").innerText(), /Исключено заданий\s+1/);
  await action("remove0").click();
  assert.ok(await focused(action("cancel")));
  await page.keyboard.press("Escape");
  assert.ok(await focused(action("remove0")));
  assert.equal(await action("yes").count(), 0);

  await action("preset2").click();
  await nav("Макрос").click();
  const limit = body.locator("[data-number=limit]");
  await limit.fill("-1");
  for (const submit of [() => page.click("#run"), () => page.keyboard.press("F1")]) {
    await body.evaluate(el => el.scrollTop = el.scrollHeight);
    await page.focus("#run");
    await submit();
    assert.ok(await limit.evaluate(el => {
      const r = el.getBoundingClientRect(), container = el.closest("#bodyNL").getBoundingClientRect();
      return el.matches(":invalid:focus") && el.validationMessage && r.top >= container.top && r.bottom <= container.bottom;
    }), "Invalid field should be visible and focused");
  }
  assert.deepEqual(await page.evaluate(() => window.messages.filter(
    msg => ["start", "launch", "profile"].includes(msg.action))), []);
  assert.deepEqual(errors, []);
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM || "/usr/bin/chromium"});
  try {
    await check(browser);
    console.log("PASS active navigation, local dates, profile focus, partial telemetry and invalid start");
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
