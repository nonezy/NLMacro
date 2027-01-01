// Isolated NL Setup renderer. No system changes, downloads, game clients or desktop input.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const asset = name => fs.readFileSync(path.resolve(__dirname, "../installer", name), "utf8");

const release = {
  version: "0.1.6-beta-6", size: 150739448, language: "ru", theme: "dark",
  command: "'/tmp/NL Macro.AppImage' --appimage-extract-and-run --install",
  links: {discord: "https://example.test/discord", github: "https://example.test/", manual: "https://example.test/manual"},
};
const report = {
  system: "Linux", arch: "x86_64", supported: true, root: false, installation: "absent", alongside: false,
  desktop: {name: "Hyprland", session: "wayland", backend: "Hyprland", supported: true, missing: []},
  input: {name: "/dev/uinput", supported: true}, launchable: true,
  clients: [
    {source: "flatpak", name: "Nightcap", package: "io.github.CoderDayton.nightcap", version: "0.7.2"},
    {source: "foreign", name: "Nightcap", package: "nightcap", version: "0.7.2-1"},
  ],
};
async function setup(browser, options = {}) {
  const page = await browser.newPage({viewport: {width: 1024, height: 650}, reducedMotion: "reduce"});
  page.setDefaultTimeout(2500);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route(/^https?:/, route => {
    errors.push("Unexpected network request");
    return route.abort();
  });
  await page.evaluate(() => {
    window.actions = [];
    window.webkit = {messageHandlers: {setup: {postMessage: action => window.actions.push(action)}}};
  });
  await page.setContent(asset("index.html")
    .replace("/* styles */", () => asset("ui.css"))
    .replace("/* application */", () => asset("ui.js"))
    .replace("/* release */", () => JSON.stringify({...release, ...options}).replaceAll("<", "\\u003c")));
  const actions = () => page.evaluate(() => window.actions.splice(0));
  const send = (event, data) => page.evaluate(msg => window.onSetupEvent(msg), {event, data});
  const item = selector => page.locator(selector);
  const click = selector => item(selector).click();
  const close = async () => {
    await page.close();
    assert.deepEqual(errors, []);
  };
  assert.deepEqual(await actions(), ["check"]);
  assert.ok(await item(".primary").isDisabled());
  return {page, actions, send, item, click, close};
}

async function lifecycle(browser) {
  const {page, send, item, click, actions, close} = await setup(browser);
  await send("report", report);
  assert.equal(await item(".channel").textContent(), "0.1.6 Beta 6");
  assert.equal(await item(".size b").textContent(), "151 МБ");
  assert.equal(await item(".primary").textContent(), "Установить и открыть");
  assert.equal(await item(".open").textContent(), "Открыть без установки");
  await click(".open");
  assert.deepEqual(await actions(), ["open"]);
  await click(".primary");
  assert.ok(await item(".primary").isDisabled());
  assert.ok(await item(".open").isDisabled());
  assert.ok(await item(".refresh").isDisabled());
  await send("progress", {stage: "verify", percent: 5});
  assert.match(await item(".step").textContent(), /SHA-256/);
  await send("progress", {stage: "copy", percent: 26});
  assert.match(await item(".step").textContent(), /Копируем/);
  await click("[data-act=cancel]");
  await send("finished", "cancelled");
  assert.deepEqual(await actions(), ["install", "cancel"]);
  assert.ok(await item(".primary").isEnabled());
  for (const code of ["checksum", "storage", "install", "busy", "source", "conflict"]) {
    await click(".primary");
    await send("finished", code);
    assert.ok(await item(".error").isVisible());
    assert.ok((await item(".error").textContent()).length > 8);
    assert.deepEqual(await actions(), ["install"]);
  }
  for (const [installation, verb] of [["repair", "Восстановить"], ["update", "Обновить"]]) {
    await click(".refresh");
    await send("report", {...report, installation});
    assert.equal(await item(".primary").textContent(), verb + " и открыть");
    if (installation === "update")
      assert.match(await item(".subtitle").textContent(), /сохранением настроек/);
    assert.deepEqual(await actions(), ["check"]);
  }
  await click(".primary");
  await send("progress", {stage: "install", percent: 97});
  assert.ok(await item("[data-act=cancel]").isDisabled());
  assert.equal(await item(".track").getAttribute("aria-valuenow"), "97");
  await send("finished", "success");
  await send("finished", "success"); // A late duplicate must not launch again.
  assert.deepEqual(await actions(), ["install", "open"]);
  assert.ok(await item(".open").isHidden());
  assert.equal(await item(".primary").textContent(), "Открыть NLMacro");
  await item(".primary").focus();
  await page.keyboard.press("Enter");
  assert.deepEqual(await actions(), ["open"]);
  await close();
}

async function diagnostics(browser) {
  const {send, item, click, actions, close} = await setup(browser, {language: "en", theme: "light"});
  await send("report", {...report, installation: "conflict"});
  assert.ok(await item(".primary").isDisabled());
  assert.match(await item(".error").textContent(), /symbolic link/);
  await click(".open");
  assert.deepEqual(await actions(), ["open"]);
  for (const overrides of [{root: true}, {supported: false}]) {
    await click(".refresh");
    await send("report", {...report, ...overrides});
    assert.ok(await item(".primary").isDisabled());
    assert.ok(await item(".open").isDisabled());
  }
  await click(".refresh");
  await send("report", null);
  assert.match(await item(".error").textContent(), /Check again/);
  await click(".refresh");
  const x11 = {...report, desktop: {name: "Xfce", backend: "X11", session: "x11", supported: true},
               input: {name: "XTEST", supported: true}, uinput: false};
  await send("report", x11);
  assert.equal(await item(".problem").count(), 0);
  assert.equal(await item("[data-row='3'] .value").textContent(), "XTEST");
  await click("[data-row='2']");
  assert.match(await item("#nl-row2").textContent(), /0\.7\.2 .*nightcap 0\.7\.2-1/);
  await click(".refresh");
  await send("report", {...x11, input: {name: "XTEST", supported: false},
    desktop: {...x11.desktop, name: "niri", session: "wayland", backend: "XWayland", supported: false, missing: ["DISPLAY"]},
    clients: [{...report.clients[0], name: "<em>Name</em>", package: "<b>Package</b>"}]});
  await click("[data-row='1']");
  assert.match(await item("#nl-row1").textContent(), /DISPLAY/);
  assert.equal(await item(".checks em,.checks b").count(), 0);
  await click("[data-row='3']");
  await click("[data-help='2']");
  assert.equal(await item("h1").textContent(), "FAQ");
  assert.match(await item("#nl-a2").textContent(), /XTEST/);
  await close();
}

async function pages(browser, version = release.version) {
  const {page, send, item, click, actions, close} = await setup(browser, {version});
  await send("report", report);
  const surface = () => item(".window").evaluate(el => getComputedStyle(el).backgroundColor);
  const dark = await surface();
  for (const lang of ["en", "ru"]) {
    await click(".language");
    await click('[data-lang="' + lang + '"]');
    await click(".theme");
    assert.deepEqual(await actions(), ["language:" + lang, lang === "en" ? "theme:light" : "theme:dark"]);
    assert.equal((await surface()) === dark, lang === "ru");
    assert.equal(await item("html").getAttribute("lang"), lang);
    for (const width of [1024, 850, 660, 420]) {
      await page.setViewportSize({width, height: 650});
      for (const name of ["home", "command", "guide", "news", "faq", "support"]) {
        await click((name === "command" ? "" : ".navitem") + '[data-go="' + name + '"]');
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name + " " + width);
        if (name === "home") {
          assert.ok(await item(".checks").evaluate(el => el.getBoundingClientRect().bottom <= innerHeight));
          if (process.env.SETUP_PREVIEW) await page.screenshot({path: path.join(process.env.SETUP_PREVIEW, lang + "-" + width + ".png")});
        } else if (name === "command") {
          assert.equal(await item("#nl-install").textContent(), release.command);
          await click("[data-copy=install]");
          assert.deepEqual(await actions(), ["copy:install"]);
          await send("copied", "install");
          assert.ok(await item("[data-copy=install]").isDisabled());
        } else if (name === "guide") {
          await click("[data-mode=background]");
          assert.match(await item("#nl-page").textContent(), /Xephyr/);
        } else if (name === "news") {
          const news = await item("#nl-page").textContent();
          assert.match(news, /Flarg/);
          assert.match(news, /Nightcap/);
          assert.match(news, lang === "en" ? /In development.*Jester.*Drive/ : /В разработке.*Jester.*Drive/);
          assert.match(news, /Auto Pop/);
          assert.match(news, /Resonance/);
          assert.ok(news.includes(version.replace("-beta-", " Beta ")));
          assert.match(news, /\/stats/);
          if (version === "0.2.2") {
            assert.match(news, /0\.2\.0.*0\.2\.1.*Beta 2.*6/);
            assert.match(news, lang === "en" ? /cutscene.*45 seconds/i : /катсцен.*45 секунд/i);
            assert.match(news, /Biome Selector.*30.*90/);
            assert.match(news, /Biome Selector.*SNOWY.*NORMAL/);
          }
          assert.match(news, /экспериментальн|experimental/i);
          assert.match(news, /Beta 2.*3/);
        } else if (name === "support") {
          await click("[data-copy=github]");
          assert.deepEqual(await actions(), ["copy:github"]);
        }
      }
    }
  }
  await close();
}

async function returnPath(browser) {
  for (const installation of ["source", "installed"]) {
    const source = installation === "source";
    const {send, item, click, actions, close} = await setup(browser,
      source ? {size: 0, command: ""} : {fromMacro: true, language: "en"});
    await send("report", {...report, installation});
    assert.deepEqual(await actions(), []);
    if (source) {
      assert.ok(await item(".size").isHidden());
      assert.ok(await item(".primary").isDisabled());
      assert.ok(await item(".secondary").isDisabled());
    } else {
      assert.equal(await item(".primary").textContent(), "Back to macro");
      await click(".navitem[data-go=faq]");
      assert.equal(await item(".open").textContent(), "Back to macro");
    }
    await click(".open");
    assert.deepEqual(await actions(), ["open"]);
    await close();
  }
}

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM || "/usr/bin/chromium"});
  try {
    await pages(browser, "0.2.2");
    console.log("NL Setup · 0.2.2 pages OK");
    for (const test of [lifecycle, diagnostics, pages, returnPath]) {
      await test(browser);
      console.log("NL Setup · " + test.name + " OK");
    }
  } finally {
    await browser.close();
  }
})();
