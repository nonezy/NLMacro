// Test WebKit message shapes with an isolated Playwright renderer. No game or network.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

(async () => {
  const fixtures = JSON.parse(execFileSync("python3", ["-c", `
import desktop_config, desktop_environment as de, season, json, memory_rewards
from event_actions import HEAVENLY_BATCH, LUCKY_FP
from plan_catalog import catalog
modes = {**de.DESKTOP_MODES, "fixture": "Example WM"}
env = dict(XDG_CURRENT_DESKTOP="GNOME", XDG_SESSION_TYPE="wayland")
desktop = dict(modes=modes, session="GNOME · Wayland", background=de.background_server(env),
               backends={name: de.backend_name(env, mode=name) for name in modes})
print(json.dumps([dict(settings=desktop_config.DEFAULTS, desktop=desktop, catalog=catalog(), beta=season.BETA, stage=n, features=list(season.allowed(n)),
                       heavenly_order=dict(count=HEAVENLY_BATCH, unit=LUCKY_FP),
                       rewards=memory_rewards.NAMES if n >= 6 else []) for n in range(2,7)]))
`]));
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM || "/usr/bin/chromium"});
  try {
    for (const data of fixtures) {
      const n = data.stage;
      assert.equal(data.beta,6);
      const p = await browser.newPage({viewport:{width:974,height:850}, reducedMotion:"reduce"});
      const errors = [];
      p.on("pageerror", e => errors.push(e.message));
      await p.route(/^https?:/, route => route.abort());
      await p.addInitScript(() => {
        window.messages = [];
        window.webkit = {messageHandlers:{nlmacro:{postMessage: raw => window.messages.push(JSON.parse(raw))}}};
      });
      if (n === 6) await p.addInitScript(() => {
        const supports = CSS.supports.bind(CSS);
        CSS.supports = (...args) => args[0] !== "appearance: base-select" && supports(...args);
      });
      await p.goto(pathToFileURL(path.resolve("ui/index.html")).href);
      await p.evaluate(d => window.receive({...d, profiles:{Normal:d.settings}}), data);
      const nav = page => p.locator('nav [data-page="' + page + '"]');
      const control = key => p.locator('#bodyNL [data-season="' + key + '"]');
      const checkNotes = async (en, ...terms) => {
        const notes = p.locator('#bodyNL .dev-note[role="note"]');
        const strings = await notes.allInnerTexts();
        assert.ok(strings.length && strings.every(t => t.startsWith(en ? "In development" : "В разработке")));
        assert.ok(await notes.evaluateAll(els => els.every(el =>
          el.getBoundingClientRect().height > 0 && el.scrollWidth <= el.clientWidth)));
        assert.ok(await notes.evaluateAll(els => els.every(note =>
          [...document.querySelectorAll(note.dataset.for)].some(el =>
            el.getAttribute("aria-describedby")?.split(" ").includes(note.id)))));
        if (en) assert.doesNotMatch(strings.join(" "), /[а-яё]/i);
        for (const term of terms) assert.ok(strings.some(t => t.includes(term)), term);
      };
      const sent = () => p.evaluate(() => window.messages.at(-1));
      const run = p.locator("#run");
      if (n === 6) {
        await nav("Макрос").click();
        await checkNotes(false, "2496×1664", "Memory Match", "Auto Rejoin", "Daily Rewards");
        await p.locator('[data-fold="rewards"] summary').click();
        assert.equal(await p.locator("[data-reward]").count(), 25);
        assert.doesNotMatch(await p.locator("#bodyNL").innerText(), /Blood Pack|Hallow Point/);
        const layout = () => p.evaluate(() => ["nav","header",".langNL"].map(
          selector => document.querySelector(selector).getBoundingClientRect().top));
        const positions = await layout();
        const panel = p.locator("#bodyNL");
        await panel.evaluate(el => el.scrollTop = el.scrollHeight);
        assert.ok(await panel.evaluate(el => el.scrollTop > 0 && window.scrollY === 0));
        assert.deepEqual(await layout(), positions);
        for (const width of [420, 724]) {
          await p.setViewportSize({width, height:540});
          assert.ok(await p.evaluate(() => {
            const lang = document.querySelector(".langNL select");
            const body = document.querySelector("#bodyNL");
            return lang.getBoundingClientRect().width > 100 && lang.getBoundingClientRect().right <= innerWidth &&
              body.scrollWidth <= body.clientWidth && body.clientHeight > 200 && !window.scrollY;
          }));
        }
        await p.setViewportSize({width:974, height:850});
        await nav("Подключение").click();
        await checkNotes(false, "FPS");
        assert.equal(await panel.evaluate(el => el.scrollTop), 0);
        assert.equal(await p.locator('#client, [data-select="client"]').count(), 0);
        assert.doesNotMatch(await p.locator("#nlm").innerText(), /Sober/i);
        assert.match(await p.locator("#launch").innerText(), /Nightcap/);
        await p.click("[data-act=save]");
        assert.equal((await sent()).settings.launch_client, "Nightcap");
        await p.click("#launch");
        assert.equal((await sent()).client, "Nightcap");
        await p.click("[data-act=calibrate]");
        const popup = p.locator("#calibration");
        const request = await sent();
        assert.equal(request.op, "open");
        const measurement = {dialog:request.dialog, key:"collection", entries:[],
          buttons:{collection:"Collection", play:"Play"}, message:"OK", measuring:false, measured:false};
        const answer = state => p.evaluate(calibration => window.receive({calibration}), state);
        await answer(measurement);
        assert.ok(await popup.isVisible());
        await p.keyboard.press("F1");
        assert.deepEqual(await sent(),request);
        await popup.locator("#cal-key").selectOption("play");
        assert.equal((await sent()).key, "play");
        await answer({...measurement,key:"play"});
        await popup.locator("[data-cal=measure]").click();
        assert.equal((await sent()).op, "measure");
        await answer({...measurement,key:"play",measuring:true});
        assert.ok(await popup.locator("[data-cal=measure]").isDisabled());
        await p.keyboard.press("Escape");
        assert.equal((await sent()).op, "close");
        assert.ok(!await popup.isVisible());
        await p.click("[data-act=calibrate]");
        const id = (await sent()).dialog;
        await answer({...measurement,measured:true});
        assert.ok(await popup.locator("[data-cal=save]").isDisabled());
        await answer({...measurement,dialog:id,measured:true});
        await popup.locator("[data-cal=save]").click();
        assert.deepEqual(await sent(), {action:"calibrate",dialog:id,op:"save"});
        await answer({...measurement,dialog:id,entries:["Nightcap · 1600×900 · X 5 · Y 10"]});
        await popup.locator("[data-cal=reset]").click();
        assert.deepEqual(await sent(), {action:"calibrate",dialog:id,op:"reset",index:0});
        await popup.locator(".cal-head [data-cal=close]").click();
        assert.ok(!await popup.isVisible());
      }
      async function shortcut(label, key) {
        assert.equal(await run.getAttribute("aria-keyshortcuts"), key);
        assert.equal(await run.locator("kbd").innerText(), key);
        assert.ok(await run.locator("kbd").isVisible());
        assert.ok((await run.innerText()).includes(label));
        assert.match(await run.getAttribute("title"), /F1.*F2/);
      }
      const running = value => p.evaluate(running => window.receive({
        live: {running, logs: [], clocks: {}, counts: {}, busy: false, background: false}
      }), value);
      if (n === 6) {
        await nav("Сеанс").click();
        await p.evaluate(() => window.receive({
          live: {running:true, logs:[], clocks:{}, counts:{}, busy:false, background:false, bag:27, bagTarget:28}
        }));
        assert.match(await p.locator("#bodyNL").innerText(), /До продажи осталось · 1/);
        assert.match(await p.locator("#bodyNL").innerText(), /27 \/ 28/);
        await p.evaluate(() => window.receive({
          live: {running:true, logs:[], clocks:{grail:"00:56:42"}, counts:{}, busy:false, background:false,
                 grail:["WINDY","SNOWY","RAINY"]}
        }));
        const buff = p.locator(".grail-buff");
        assert.match(await buff.innerText(), /Эффект Грааля/);
        assert.match(await buff.innerText(), /WINDY · SNOWY · RAINY/);
        const timer = p.locator('[data-clock="grail"]');
        assert.equal(await timer.textContent(),"00:56:42");
        await p.evaluate(() => window.receive({clocks:{grail:"00:56:41"}}));
        assert.equal(await timer.textContent(),"00:56:41");
        await p.selectOption(".langNL select","English");
        assert.match(await buff.innerText(), /Grail buff/);
        await p.selectOption(".langNL select","Русский");
        await running(false);
        assert.equal(await timer.count(),0);
        await nav("Статистика").click();
        await p.evaluate(() => window.receive({stats:{runs:1, rows:[["WINDY",2]], recent:[], metrics:["01:00:00","4","4"], fp:[1000,6250,-5250,2]}}));
        assert.match(await p.locator("#bodyNL").innerText(), /WINDY/);
        assert.match(await p.locator("#bodyNL").innerText(), /Итог, FP\s*-5250/);
        assert.match(await p.locator("#bodyNL").innerText(), /Продаж без данных FP\s*2/);
        await p.evaluate(() => window.receive({stats:{error:"Не удалось прочитать статистику."}}));
        assert.match(await p.locator("#bodyNL").innerText(), /Не удалось прочитать статистику/);
        assert.doesNotMatch(await p.locator("#bodyNL").innerText(), /WINDY/);
      }
      if (n >= 3) await shortcut("Запустить", "F1");
      else assert.equal(await run.locator("kbd").count(), 0);
      await nav("Ауры").click();
      await control("notify_aura").check();
      await control("aura_floor").selectOption("100000");
      await control("keep_aura").fill("3");
      await p.locator('[data-act=save]').click();
      const sets = (await sent()).settings;
      assert.equal(sets.keep_aura,3);
      assert.equal(sets.aura_floor,100000);
      assert.equal(sets.notify_aura,true);
      assert.equal(await nav("Зелья").isVisible(),n>=4);
      if (n>=4) {
        await nav("Зелья").click();
        await checkNotes(false, "Auto Pop");
        const biomes = p.locator('[data-pick="biome"]');
        assert.doesNotMatch(await biomes.textContent(), /BLOOD RAIN|GRAVEYARD|PUMPKIN MOON/);
        for (const biome of ["THE HYPERSPACE REALM", "THE NULL'S EXISTENCE"]) {
          await biomes.selectOption(biome);
          assert.match(await biomes.locator("..").innerText(), /разработчики/);
        }
        await p.selectOption('[data-pick="biome"]', "GLITCHED");
        await p.selectOption('[data-pick="new"]', "Heavenly Potion");
        await p.click('[data-plan=add]');
        await p.selectOption('[data-pick="new"]', "Lucky Potion");
        await p.click('[data-plan=add]');
        const amount = p.locator('[data-amount="count:1"]');
        for (const invalid of ["0", "1.5", "101", ""]) {
          await amount.fill(invalid);
          const before = await sent();
          await p.keyboard.press("F1");
          assert.deepEqual(await sent(), before);
          await biomes.selectOption("NORMAL");
          assert.equal(await biomes.inputValue(), "GLITCHED");
          assert.equal(await amount.inputValue(), invalid);
        }
        await amount.fill("100");
        await p.click('[data-plan="up:1"]');
        await p.selectOption('[data-pick="biome"]', "RAINY");
        await p.selectOption('[data-pick="new"]', "Speed Potion");
        await p.click('[data-plan=add]');
        await p.click('[data-plan="group:GLITCHED"]');
        await p.click('[data-act=save]');
        assert.equal((await sent()).settings.pop_rules, "GLITCHED=Lucky Potion*100;GLITCHED=Heavenly Potion*1;RAINY=Speed Potion*1");
        await control("auto_pop").check();
        if (n>=5) await p.click('[data-plan="tab:craft"]');
        assert.equal(await control("auto_craft").isVisible(), n>=5);
        assert.equal(await control("auto_heavenly_fp").isVisible(), n>=5);
        assert.equal(await control("auto_heavenly").count(), 0);
        if (n>=5) {
          assert.match(await control("craft_route").locator("..").textContent(), /голубой портал.*открой котёл/);
          await checkNotes(false, "Стеллы", "Auto Heavenly", "FP");
          const permission = control("auto_heavenly_fp");
          assert.match(await permission.locator("..").textContent(), /250 Lucky Potion у Flarg за 6 250 FP.*25 FP/);
          assert.equal(await permission.isChecked(), false);
          await permission.check();
          await p.click('[data-plan="recipe:Fortune Potion I"]');
          await p.click('[data-plan="recipe:Fortune Potion I"]');
          await p.click('[data-plan="recipe:Haste Potion III"]');
          await p.click('[data-plan="down:0"]');
          await p.click('[data-act=save]');
          const untimed = "Haste Potion III*1;Fortune Potion I*2";
          assert.equal((await sent()).settings.craft_rules, untimed);
          const minutes = p.locator('[data-amount="minutes:1"]');
          assert.equal(await minutes.inputValue(), "0");
          assert.equal(await minutes.getAttribute("max"), "1440");
          await minutes.fill("5");
          await p.click('[data-plan="up:1"]');
          assert.equal(await p.locator('[data-amount="minutes:0"]').inputValue(), "5");
          await p.click('[data-plan="down:0"]');
          await p.click('[data-act=save]');
          const queue = untimed + "~5";
          assert.equal((await sent()).settings.craft_rules, queue);
          await p.selectOption('[data-pick="recipe"]', "Fortune Potion II");
          assert.equal(await p.locator('[data-plan^="recipe:"]').count(), 0);
          await p.click('[data-act=save]');
          assert.equal((await sent()).settings.craft_single, "Fortune Potion II");
          assert.equal((await sent()).settings.craft_rules, queue);
          await p.selectOption('[data-pick="recipe"]', "");
          assert.equal(await p.locator('[data-amount="count:1"]').inputValue(), "2");
          assert.equal(await minutes.inputValue(), "5");
          await minutes.fill("0");
          await p.click('[data-act=save]');
          assert.equal((await sent()).settings.craft_rules, untimed);
          await p.click('[data-plan="tab:shop"]');
          await checkNotes(false, "Mari", "чека Jester");
          for (const [shop, currency, item, price] of [["Mari","buy_budget","Lucky Potion","1000"], ["Jester","jester_budget","Rune of Wind","50"]]) {
            await p.click('[data-plan="group:'+shop+'"]');
            await control(currency).fill(price);
            await p.selectOption('[data-pick="new"]', item);
            await p.fill('[data-price]',price);
            await p.click('[data-plan=add]');
          }
          await p.click('[data-act=save]');
          const saved = (await sent()).settings;
          assert.equal(saved.buy_rules,"Mari=Lucky Potion*1@1000;Jester=Rune of Wind*1@50");
          assert.equal(saved.buy_budget,1000);
          assert.equal(saved.jester_budget,50);
          assert.equal(saved.merchant_buy,false);
          assert.equal(saved.merchant_auto,false);
          const trips = control("merchant_expchat");
          assert.equal(saved.merchant_expchat,false);
          assert.equal(saved.merchant_chat_ocr,false);
          assert.match(await control("merchant_auto").locator("..").textContent(), /Nightcap из NLMacro.*только по журналу.*Чат можно закрыть/);
          assert.match(await trips.locator("..").textContent(), /Объявления из журнала ExpChat.*точном совпадении.*нет автора.*имитировать.*приватный сервер.*торговца, цену и бюджет/);
          assert.ok(await trips.isDisabled());
          assert.ok(await control("merchant_auto").isDisabled());
          await control("merchant_buy").check();
          assert.ok(await trips.isDisabled());
          await control("merchant_auto").check();
          assert.ok(await trips.isEnabled());
          assert.equal(await trips.isChecked(),false);
          await trips.check();
          await p.click('[data-act=save]');
          assert.equal((await sent()).settings.merchant_auto,true);
          assert.equal((await sent()).settings.merchant_expchat,true);
          assert.equal((await sent()).settings.merchant_chat_ocr,false);
          await control("merchant_auto").uncheck();
          assert.ok(await trips.isDisabled());
          assert.equal(await trips.isChecked(),false);
          await control("merchant_auto").check();
          assert.equal(await trips.isChecked(),false);
          await trips.check();
          await control("merchant_buy").uncheck();
          assert.equal(await control("merchant_auto").isChecked(), false);
          assert.ok(await trips.isDisabled());
          assert.equal(await trips.isChecked(),false);
          await p.click('[data-act=save]');
          assert.equal((await sent()).settings.merchant_auto,false);
          assert.equal((await sent()).settings.merchant_expchat,false);
          assert.equal(await p.locator('[data-plan="group:Rin"]').count(),0);
          await p.fill('[data-amount="count:0"]', "4");
          const maximum = p.locator('[data-plan="max:0"]');
          await maximum.click();
          await p.click('[data-act=save]');
          assert.equal((await sent()).settings.buy_rules,"Mari=Lucky Potion*1@1000;Jester=Rune of Wind*MAX@50");
          assert.equal(await maximum.getAttribute("aria-pressed"), "true");
          assert.equal(await p.locator('[data-amount="count:0"]').count(), 0);
          assert.equal((await sent()).settings.jester_budget,50);
          assert.equal((await sent()).settings.merchant_buy,false);
          await maximum.click();
          assert.equal(await maximum.getAttribute("aria-pressed"), "false");
          assert.equal(await p.locator('[data-amount="count:0"]').inputValue(), "4");
          if (n === 6) {
            // A quantity change must not restore a previous, higher cap.
            const price = p.locator('[data-amount="price:0"]');
            await price.fill("");
            await p.fill('[data-amount="count:0"]', "2");
            assert.equal(await price.inputValue(), "");
            const before = await p.evaluate(() => window.messages.length);
            await p.keyboard.press("F1");
            assert.equal(await p.evaluate(() => window.messages.length), before);
            await p.keyboard.press("F2");
            assert.equal((await sent()).action,"stop");
            await price.fill("25");
            await p.click('[data-act=save]');
            assert.equal((await sent()).settings.buy_rules,"Mari=Lucky Potion*1@1000;Jester=Rune of Wind*2@25");
          }
          await p.click('[data-plan="tab:pop"]');
        }
      }
      await nav("Макрос").click();
      assert.equal(await control("stop_minutes").isVisible(), n>=3);
      if (n>=3) {
        await control("stop_minutes").fill("75");
        await p.keyboard.press("F1");
        assert.equal((await sent()).action,"start");
        assert.equal((await sent()).settings.stop_minutes,75);
        if (n>=5) assert.equal((await sent()).settings.auto_heavenly_fp,true);
        await running(true);
        await shortcut("Стоп", "F2");
        const messages = await p.evaluate(() => window.messages.length);
        await p.keyboard.press("F1");
        await p.keyboard.press("Shift+F2");
        assert.equal(await p.evaluate(() => window.messages.length), messages);
        await p.keyboard.press("F2");
        assert.equal((await sent()).action,"stop");
        await running(false);
        await shortcut("Запустить", "F1");
      }
      if (n>=6) {
        await nav("Биомы").click();
        assert.match(await p.locator("#help-auto_selector").textContent(), /Экспериментальная.*Drive.*не проверена/);
        assert.match(await control("auto_selector").getAttribute("aria-describedby"), /^help-auto_selector dev-note-\d+$/);
        await checkNotes(false, "последнего Drive");
        assert.equal(await control("auto_selector").isChecked(), false);
        assert.equal(await control("selector_snowy").isChecked(), false);
        await control("selector_snowy").check();
        await p.click('[data-plan="drive"]');
        assert.equal(await p.locator('[data-pick="drive:0"]').inputValue(), "STARFALL");
        await p.click('[data-act=save]');
        assert.equal((await sent()).settings.selector_snowy, true);
        assert.equal((await sent()).settings.auto_selector, false);
        await p.click('[data-plan="remove:drive:0"]');
        await control("selector_snowy").uncheck();
        await p.click('[data-plan="drive"]');
        await p.click('[data-plan="drive"]');
        await p.selectOption('[data-pick="drive:1"]', "SAND STORM");
        await p.fill('[data-amount="minute:1"]',"120");
        await p.click('[data-act=save]');
        assert.equal((await sent()).settings.selector_schedule,"0=SNOWY;120=SAND STORM");
        await nav("Макрос").click();
        await p.locator("summary:has(#rewardCount)").click();
        await p.locator('[data-reward="1"]').check();
        await p.locator('[data-act=save]').click();
        assert.equal((await sent()).settings.memory_skip,data.rewards[1]);
        await nav("Квесты").click();
        await checkNotes(false, "Delivery", "Resonance", "Auto Chalice", "1/1", "Dismiss");
        assert.match(await p.locator("#bodyNL").textContent(), /обновляет общий таймер до 60 минут/);
        assert.match(await p.locator("#bodyNL").textContent(), /NORMAL, AURORA/);
        const checkStock = control("grail_check_inventory");
        assert.equal(await checkStock.isChecked(), false);
        assert.match(await checkStock.locator("..").textContent(), /Проверять инвентарь перед походом к Граалю/);
        const checkVIP = control("grail_vip_checks");
        assert.equal(await checkVIP.isChecked(), false);
        assert.match(await checkVIP.locator("..").textContent(), /один повтор от спавна/);
        await checkVIP.check();
        await checkStock.check();
        const biomes = p.locator('[data-fold="offerings"]');
        assert.equal(await biomes.count(), 1);
        await biomes.locator("summary").click();
        assert.equal(await biomes.locator("[data-offering]").count(), 9);
        const sand = biomes.locator('[data-offering="SAND STORM"]');
        assert.match(await sand.locator("..").textContent(), /Hour Glass/);
        await sand.check();
        await biomes.locator('[data-offering="WINDY"]').check();
        await p.click('[data-act=save]');
        assert.equal((await sent()).settings.chalice_biomes, "WINDY, SAND STORM");
        assert.equal((await sent()).settings.auto_chalice, false);
        assert.equal((await sent()).settings.grail_check_inventory, true);
        assert.equal((await sent()).settings.grail_vip_checks, true);
        assert.equal((await sent()).settings.auto_resonance, false);
        await checkStock.uncheck();
        await checkVIP.uncheck();
      }
      if (n>=4) {
        await nav("Сеанс").click();
        await checkNotes(false, "Auto Pop", "Keep Aura");
        assert.doesNotMatch(await p.locator(".dev-note").innerText(), /Stop Timer|Auto Play/);
        await nav("Профили").click();
        assert.match(await p.locator(".summary").textContent(), /Auto Pop/);
        await p.locator('[data-act="preset0"]').click();
        await p.keyboard.press("F1");
        assert.equal((await sent()).settings.auto_pop, false);
        if (n>=5) assert.equal((await sent()).settings.auto_heavenly_fp,false);
        assert.equal((await sent()).settings.keep_aura, 0);
        assert.equal((await sent()).settings.stop_minutes, 0);
        await nav("Зелья").click();
        await control("auto_pop").check();
        await nav("Профили").click();
        assert.equal(await p.locator(".chosen[data-act=preset0]").count(), 0);
        assert.match(await p.locator(".summary").textContent(), /Auto Pop/);
        if (n >= 5) {
          await nav("Зелья").click();
          await p.click('[data-plan="tab:shop"]');
          await control("merchant_buy").check();
          await control("merchant_auto").check();
          await control("merchant_expchat").check();
          await p.click('[data-act=save]');
          const configured = (await sent()).settings;
          assert.equal(configured.merchant_expchat,true);
          assert.equal(configured.merchant_chat_ocr,false);
          execFileSync("python3", ["-c", "import json,sys,season; season.validate({**season.DEFAULTS, **json.load(sys.stdin)})"],
            {input: JSON.stringify(configured)});
          await nav("Профили").click();
          assert.match(await p.locator(".summary").textContent(), /Merchant Teleporter.*Объявления ExpChat/);
          await p.click('[data-act="load0"]');
          await nav("Зелья").click();
          await p.click('[data-act=save]');
          assert.equal((await sent()).settings.merchant_expchat,false);
          assert.equal((await sent()).settings.merchant_auto,false);
          assert.equal((await sent()).settings.merchant_buy,false);
        }
      }
      const keys = new Set();
      for (const label of await p.locator('nav [data-page]:visible').evaluateAll(ns=>ns.map(e=>e.dataset.page))) {
        await nav(label).click();
        for (const k of await p.locator("#bodyNL [data-season]").evaluateAll(ns=>ns.map(e=>e.dataset.season))) keys.add(k);
        assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true,label);
      }
      if (n >= 5) {
        await nav("Зелья").click();
        for (const id of ["tab:pop", "tab:craft", "tab:shop", "group:Jester", "group:Mari"]) {
          await p.click('[data-plan="'+id+'"]');
          for (const k of await p.locator("#bodyNL [data-season]").evaluateAll(ns=>ns.map(e=>e.dataset.season))) keys.add(k);
        }
      }
      const edited = ["memory_skip","pop_rules","craft_rules","craft_single","buy_rules","selector_schedule","chalice_biomes"];
      for (const k of data.features) assert.ok(keys.has(k) || edited.includes(k),"missing "+k);
      await nav("Подключение").click();
      const picker = p.locator('[data-select="desktop"]');
      const engine = p.locator('[data-select="engine"]');
      const route = p.locator("#desktopStatus");
      assert.deepEqual(await picker.locator("option").evaluateAll(opts => opts.map(o => o.value)),
                       Object.keys(data.desktop.modes));
      assert.equal(await picker.inputValue(), "auto");
      assert.equal(await route.textContent(), "Сеанс · GNOME · Wayland → XWayland");
      assert.equal(await engine.count(), 0);
      await picker.selectOption("hyprland");
      await engine.selectOption("ydotool");
      await p.locator('[data-key="Играть в отдельном окне"]').check();
      assert.equal(await engine.count(), 0);
      assert.ok((await route.textContent()).endsWith(data.desktop.background));
      assert.match(await p.locator("#bodyNL").textContent(), /XTEST/);
      await p.locator('[data-key="Играть в отдельном окне"]').uncheck();
      assert.equal(await engine.inputValue(), "ydotool");
      if (n === 6) {
        await picker.click();
        const menu = p.locator(".options:popover-open");
        assert.ok(await menu.evaluate(e => e.scrollHeight > e.clientHeight));
        await menu.getByRole("button", {name: "Example WM"}).click();
      } else {
        await picker.selectOption("fixture");
      }
      await p.selectOption(".langNL select","English");
      if (n >= 3) {
        await shortcut("Start", "F1");
        await running(true);
        await shortcut("Stop", "F2");
        await run.locator("kbd").click();
        assert.equal((await sent()).action, "stop");
        await running(false);
      }
      assert.equal(await route.textContent(), "Session · GNOME · Wayland → XWayland");
      assert.equal(await picker.inputValue(), "fixture");
      assert.equal(await picker.locator('[value="auto"]').textContent(), "Auto");
      if (n === 6) {
        for (const id of Object.keys(data.desktop.modes)) {
          await picker.selectOption(id);
          await p.locator('[data-act=save]').click();
          const saved = (await sent()).settings;
          assert.equal(saved.desktop_mode, id);
          assert.equal(saved.click_engine, "ydotool");
          assert.equal(await engine.isVisible(), data.desktop.backends[id] === "Hyprland");
        }
        await p.evaluate(d => window.receive(d), {...data,
          settings:{...data.settings, desktop_mode:"fixture", language:"en"}});
        assert.equal(await picker.inputValue(), "fixture");
        await nav("Биомы").click();
        await checkNotes(true, "last Drive");
        assert.match(await p.locator("#help-auto_selector").textContent(), /Experimental.*Drive.*not been tested/);
        assert.match(await p.locator("#help-selector_snowy").textContent(), /During XMAS/);
      }
      if (n>=5) {
        await nav("Зелья").click();
        assert.match(await nav("Зелья").textContent(), /Fortunes/);
        await p.click('[data-plan="tab:craft"]');
        assert.match(await control("craft_route").locator("..").textContent(), /blue portal.*open the cauldron/);
        await checkNotes(true, "Stella", "Auto Heavenly");
        const label = await control("auto_heavenly_fp").locator("..").textContent();
        assert.match(label, /250 Lucky Potions from Flarg for 6,250 FP.*25 FP/);
      }
      await nav("Ауры").click();
      await checkNotes(true, "Keep Aura", ...(n === 6 ? ["Eden"] : []));
      assert.match(await p.locator("#bodyNL").textContent(),/Equipped aura/);
      if (n === 6) {
        await nav("Зелья").click();
        const oldRules = "The Null’s Existence=Speed Potion*2;THE HYPERSPACE REALM=Lucky Potion*3";
        await p.evaluate(d => window.receive(d), {...data,
          settings:{...data.settings, language:"en", pop_rules:oldRules, buy_rules:"Mari=Lucky Potion*MAX@100",
                    craft_rules:"Warp Potion*2~1440;Fortune Potion I*1"}});
        await p.click('[data-plan="tab:craft"]');
        const timer = p.locator('[data-amount="minutes:0"]');
        assert.equal(await timer.inputValue(), "1440");
        assert.match(await timer.getAttribute("aria-label"), /Time limit in minutes/);
        await timer.fill("1441");
        const before = await p.evaluate(() => window.messages.length);
        await p.keyboard.press("F1");
        assert.equal(await p.evaluate(() => window.messages.length), before);
        await timer.fill("3");
        await p.click('[data-act=save]');
        assert.equal((await sent()).settings.craft_rules, "Warp Potion*2~3;Fortune Potion I*1");
        await p.click('[data-plan="tab:shop"]');
        await checkNotes(true, "Jester receipt");
        assert.match(await control("merchant_auto").locator("..").textContent(), /Nightcap from NLMacro.*Only Nightcap log.*close game chat/);
        assert.match(await control("merchant_expchat").locator("..").textContent(), /ExpChat log.*exact match.*omits the sender.*imitate.*private server.*merchant, price and budget/);
        assert.equal(await p.locator('[data-plan="max:0"]').getAttribute("aria-pressed"), "true");
        assert.match(await p.locator("#bodyNL").innerText(),/entire batch/);
        await p.click('[data-plan="tab:pop"]');
        assert.equal(await p.locator('[data-pick="biome"]').inputValue(), "THE NULL'S EXISTENCE");
        assert.match(await p.locator("#bodyNL").innerText(), /Only the game developers/);
        await p.click('[data-act=save]');
        assert.equal((await sent()).settings.pop_rules,oldRules);
        await p.locator('[data-amount="count:0"]').fill("100");
        await p.click('[data-act=save]');
        assert.equal((await sent()).settings.pop_rules,
          "THE NULL'S EXISTENCE=Speed Potion*100;THE HYPERSPACE REALM=Lucky Potion*3");
        await nav("Квесты").click();
        assert.match(await p.locator('[data-fold="offerings"] summary').textContent(), /Offering biomes/);
        await nav("Макрос").click();
        assert.match(await p.locator('[data-fold="rewards"] summary').innerText(), /Rewards to skip/);
        await nav("Квесты").click();
        const legacy = { ...data.settings, chalice_biomes: "SNOWY, <b>NEW</b>", language: "en" };
        await p.evaluate(d => window.receive(d), {...data, settings: legacy});
        assert.equal(await control("chalice_biomes").inputValue(), legacy.chalice_biomes);
        await p.click('[data-act=save]');
        assert.equal((await sent()).settings.chalice_biomes, legacy.chalice_biomes);
      }
      assert.deepEqual(errors,[]);
      if(process.env.PREVIEW && n===6) await p.screenshot({path:process.env.PREVIEW});
      await p.close();
      console.log("Beta 6 · UI stage", n - 1, "of 5 OK");
    }
  } finally { await browser.close(); }
})().catch(err=>{console.error(err); process.exitCode = 1});
