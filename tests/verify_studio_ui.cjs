// Run from the repository root with Node, Playwright and a Python with Tk.
// All controller data come from an empty temporary configuration. No worker runs.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const python = process.env.NLMACRO_PYTHON || (process.env.NLMACRO_TEST_RUNTIME
  ? path.join(process.env.NLMACRO_TEST_RUNTIME, "usr/python/bin/python3.12") : "python3");
const fixture = lang => JSON.parse(execFileSync(python, ["-B", "-c", `
import json, os, tempfile, sys
from pathlib import Path
with tempfile.TemporaryDirectory() as home:
    os.environ.update(HOME=home, XDG_CONFIG_HOME=home, XDG_STATE_HOME=home, NLMACRO_LANG=sys.argv[1])
    import desktop_config, season, memory_rewards, scenario_studio
    from event_actions import HEAVENLY_BATCH, LUCKY_FP
    from plan_catalog import catalog
    desktop_config.CONFIG = Path(home)/"desktop.json"
    print(json.dumps(dict(
        settings=dict(desktop_config.DEFAULTS, language=sys.argv[1]), catalog=catalog(), beta=season.BETA,
        stage=season.STAGE, features=list(season.allowed()), rewards=memory_rewards.NAMES,
        heavenly_order=dict(count=HEAVENLY_BATCH, unit=LUCKY_FP), editor=scenario_studio.catalog())))
`, lang]));

const validateRecipe = recipe => execFileSync(python, ["-B", "-c", `
import json, sys, tempfile, os
with tempfile.TemporaryDirectory() as home:
    os.environ.update(HOME=home, XDG_CONFIG_HOME=home, XDG_STATE_HOME=home)
    from scenario_steps import decode
    decode(json.load(sys.stdin))
`], {input:JSON.stringify(recipe)});

async function check(browser, lang) {
  const {editor, ...data} = fixture(lang);
  editor.options.push({...editor.options[0],name:"★ 321"});
  const page = await browser.newPage({viewport:{width:970,height:716}, reducedMotion:"reduce", offline:true});
  page.setDefaultTimeout(3500);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(() => {
    window.messages = [];
    window.webkit = {messageHandlers:{nlmacro:{postMessage: raw => window.messages.push(JSON.parse(raw))}}};
  });
  const dir = process.argv[2] || "ui";
  const en = lang === "en";
  await page.goto(pathToFileURL(path.resolve(dir, "index.html")).href + (en ? "#scenarios" : ""));
  const receive = packet => page.evaluate(msg => window.receive(msg), packet);
  const sent = () => page.evaluate(() => window.messages.at(-1));
  const live = (background, running=false) => receive({live:{
    background, running, busy:false, counts:{}, logs:[], clocks:{}, feedback:"", status:"Ready"
  }});
  const reply = (op, extra={}) => receive({studio:{...editor,op,ok:true,recipes:{}, ...extra}});
  const find = css => page.locator(css);
  const nav = key => find('nav [data-page="' + key + '"]');
  const control = key => find('[data-studio="' + key + '"]');
  const click = key => control(key).click();
  const field = key => find('[data-field-studio="' + key + '"]');
  const run = find("#run");
  const focused = async locator => {
    // Restoring focus may wait for a re-render. Match the new node, not a stale handle.
    await locator.and(find(":focus")).waitFor({state:"visible"});
    assert.ok(await locator.isEnabled());
  };
  const escapeTo = async locator => {
    assert.ok(await find("#studioModal").isVisible());
    await page.keyboard.press("Escape");
    await focused(locator);
    assert.ok(await find("#studioModal").isHidden());
  };
  const noOverflow = async widths => {
    for (const width of widths) {
      await page.setViewportSize({width,height:716});
      assert.ok(await find("#bodyNL").evaluate(el => el.scrollWidth <= el.clientWidth),
        lang + " horizontal overflow at " + width);
    }
  };

  await receive({...data,stage:5});
  assert.ok(await nav("Сценарии").isHidden() && await nav("Телефон").isHidden());
  await receive(data);
  assert.deepEqual(errors, []);
  assert.ok(await nav("Сценарии").isVisible() && await nav("Телефон").isVisible());
  if (!en) {
    await nav("Профили").click();
    await find('#bodyNL [data-page="Сценарии"]').click();
  }
  assert.deepEqual(await sent(), {action:"scenario",op:"open"});
  await reply("open");
  await live(false);
  assert.match(await find(".studio .dev-note").innerText(),
    en ? /In development.*Overnight.*Daily Rewards.*sale/ : /В разработке.*Ночной.*Daily Rewards.*продажи/);
  assert.match(await find(".st-title").innerText(), en ? /Overnight fishing/ : /Рыбалка до утра/);
  assert.match(await find(".st-clock").innerText(), /08:00/);
  assert.equal(await find(".st-flow li").count(), 5);
  assert.ok(await run.isDisabled());
  // The title and clock use the same command. A redraw behind the dialog
  // must still return focus to the particular button that opened it.
  await find(".st-clock").click();
  assert.ok(!(await field("daily_rewards").isChecked()));
  await field("daily_rewards").check();
  await live(true);
  assert.ok(await field("daily_rewards").isChecked());
  await escapeTo(find(".st-clock"));
  await find(".st-title").click();
  assert.ok(!(await field("daily_rewards").isChecked()), "Cancel leaves the draft unchanged");
  await live(false);
  await escapeTo(find(".st-title"));
  await click("library");
  assert.equal(await find(".st-preset").count(), 4);
  await click("template:3");
  assert.equal(await field("target").inputValue(), "WINDY");
  assert.equal(await field("on_success").inputValue(), "next");
  assert.equal(await field("on_timeout").inputValue(), "step:3");
  assert.deepEqual(await field("on_success").locator("option").evaluateAll(rows => rows.map(o => o.value)),
    ["next", "stop", "step:2", "step:3"]);
  assert.match(await field("on_timeout").locator('[value="step:3"]').textContent(), /Anti-AFK/);
  assert.match(await control("pick:0").locator(".st-route").textContent(), /→ 3/);
  await noOverflow([375,564,705,908,970]);
  await click("pick:1");
  assert.equal(await field("on_success").inputValue(), "stop");
  assert.equal(await field("on_timeout").count(), 0);
  assert.equal(await field("on_success").locator('[value="step:1"],[value="step:2"]').count(), 0);
  await click("pick:0");
  await field("on_success").selectOption("step:2");
  await click("pick:1");
  // Neither deleting an explicit destination nor moving it ahead of its
  // source should mutate the draft. The dialog offers a jump to the source.
  await click("remove");
  assert.match(await find("#studioModal").innerText(), /1 → 2/);
  await escapeTo(control("remove"));
  await click("up");
  assert.match(await find("#studioModal").innerText(), /1 → 2/);
  await click("source:0:on_success");
  await focused(field("on_success"));
  await click("down");
  await escapeTo(control("down"));
  await click("pick:1");
  await click("down");
  await click("pick:0");
  assert.equal(await field("on_success").inputValue(), "step:3");
  assert.equal(await field("on_timeout").inputValue(), "step:2");
  await click("pick:1");
  await click("remove");
  await click("source:0:on_timeout");
  await focused(field("on_timeout"));
  await field("on_timeout").selectOption("stop");
  await click("pick:1");
  await click("remove");
  await click("pick:0");
  assert.equal(await field("on_success").inputValue(), "step:2");
  assert.match(await field("on_success").locator("option:checked").textContent(), en ? /Fishing/ : /Рыбалка/);
  await click("save");
  await click("store");
  const fork = (await sent()).recipe;
  assert.deepEqual(fork.steps.map(s => s.on_success), ["step:2", "stop"]);
  assert.equal(fork.daily_rewards, false);
  validateRecipe(fork);
  await reply("save", {name:"Branch",recipes:{Branch:fork}});
  await click("library");
  await click("load:0");
  assert.equal(await field("on_success").inputValue(), "step:2");
  await click("library");
  await click("template:1");
  assert.equal(await field("target").inputValue(), "25");
  assert.equal(await find(".st-flow li").count(), 2);
  await click("library");
  await click("template:2");
  await click("replace:template:2");
  assert.match(await find(".st-flow").innerText(), /Memory Match/);
  await click("library");
  await click("template:0");
  await click("replace:template:0");
  assert.equal(await find(".st-flow li").count(), 5);
  const beforeEdit = await sent();
  await page.keyboard.press("F1");
  assert.deepEqual(await sent(), beforeEdit);
  await click("pick:1");
  assert.equal(await field("condition").count(), 0);
  await click("pick:0");
  await field("condition").selectOption("caught");
  await field("target").fill("0");
  await click("save");
  assert.ok(!await find("#studioModal").isVisible());
  assert.deepEqual(await sent(), beforeEdit);
  await field("target").fill("25");
  await field("minutes").fill("50");
  await field("on_timeout").selectOption("next");
  await noOverflow([375,420,705,725,908,1440,970]);
  await click("down");
  assert.equal(await field("target").inputValue(), "25");
  await click("up");
  assert.ok(await control("up").isDisabled());
  await focused(control("pick:0"));
  assert.equal(await control("pick:0").getAttribute("aria-pressed"), "true");
  await click("pick:3");
  await click("down");
  assert.ok(await control("down").isDisabled());
  await focused(control("pick:4"));
  assert.equal(await control("pick:4").getAttribute("aria-pressed"), "true");
  await click("up");
  await click("add");
  await click("remove");
  await focused(control("pick:4"));
  assert.equal(await control("pick:4").getAttribute("aria-pressed"), "true");
  await click("add");
  await field("action").selectOption(String(editor.options.length - 1));
  assert.match(await find(".st-flow").innerText(), en ? /Profile · 321/ : /Профиль · 321/);
  assert.doesNotMatch(await find(".st-inspector").innerText(), /★ 321/);
  assert.match(await find(".st-help").innerText(), en ? /gameplay/ : /игровые настройки/);
  const afk = editor.options.findIndex(o => o.name === "Anti-AFK");
  assert.ok(afk >= 0);
  await field("action").selectOption(String(afk));
  assert.equal(await field("condition").locator('[value="caught"]').count(), 0);
  await field("condition").selectOption("merchant");
  const merchant = editor.named.merchant.at(-1);
  await field("target").selectOption(merchant);
  assert.equal(await find(".st-flow li").count(), 6);
  await nav("Профили").click();
  await nav("Сценарии").click();
  await reply("open");
  assert.equal(await field("target").inputValue(), merchant, "Draft must survive navigation");
  await click("new");
  assert.ok(await control("replace:new").isVisible());
  await escapeTo(control("new"));

  const name = "Lake <b> & Night";
  await click("save");
  await escapeTo(control("save"));
  await click("save");
  await find("#stName").fill(name);
  await field("stop").fill("25:10");
  await field("daily_rewards").check();
  await click("store");
  assert.ok(await find("#studioModal").isVisible());
  assert.ok(await field("daily_rewards").isChecked());
  await field("stop").fill("07:30");
  await click("store");
  const save = await sent();
  assert.equal(save.op, "save");
  assert.equal(save.name, name);
  const {recipe} = save;
  assert.equal(recipe.stop_time, "07:30");
  assert.equal(recipe.daily_rewards, true);
  assert.ok(recipe.steps.every(step => !("daily_rewards" in step)));
  assert.deepEqual(recipe.steps[0], {...editor.template.steps[0],minutes:50,condition:"caught",target:25,on_timeout:"next"});
  assert.equal(recipe.steps.at(-1).target, merchant);
  assert.deepEqual(recipe.steps.at(-1).profile, editor.options[afk].profile);
  validateRecipe(recipe);
  const stored = {name,recipes:{[name]:recipe}};
  await reply("save", stored);
  await focused(control("save"));
  await click("save");
  await click("store");
  assert.ok(!(await sent()).overwrite);
  await reply("save", {...stored,ok:false,conflict:true});
  await click("overwrite");
  assert.deepEqual(await sent(), {...save,overwrite:true});
  await reply("save", stored);
  await focused(control("save"));
  await click("new");
  assert.equal(await find(".st-flow li").count(), 0);
  await click("library");
  await click("load:0");
  assert.equal(await find(".st-title bdi").textContent(), name);
  await find(".st-clock").click();
  assert.ok(await field("daily_rewards").isChecked());
  await escapeTo(find(".st-clock"));
  await live(true, true);
  assert.ok(await nav("Сценарии").isVisible());
  assert.ok(await control("add").isEnabled());
  await run.click();
  assert.equal((await sent()).action, "stop");
  await live(true);
  await page.keyboard.press("F1");
  assert.equal((await sent()).action, "stop");
  await run.click();
  assert.equal((await sent()).action, "stop", "Run must first request confirmation");
  assert.match(await find("#studioModal p").innerText(), /Daily Rewards/);
  await escapeTo(run);
  await run.click();
  await click("launch");
  assert.deepEqual(await sent(), {action:"scenario",op:"start",recipe});
  await reply("start", stored);
  await receive({scenarioRun:{active:true,index:1,history:["done"],message:"2 / 6"}});
  await live(true,true);
  assert.ok(await control("add").isDisabled());
  assert.ok(await find(".st-clock").isDisabled());
  assert.ok(await field("minutes").isDisabled());
  assert.ok(await field("on_success").isDisabled());
  await receive({scenarioRun:{active:true,index:2,history:["done","bypass"],message:"3 / 6"}});
  assert.equal(await control("pick:0").locator(".st-done").count(), 1);
  assert.equal(await control("pick:1").locator(".st-done").count(), 0);
  assert.match(await control("pick:1").innerText(), en ? /Bypassed/ : /Пропущено по переходу/);
  assert.equal(await control("pick:2").getAttribute("aria-current"), "step");
  await page.keyboard.press("F2");
  assert.equal((await sent()).action, "stop");
  await receive({scenarioRun:{active:false,index:1,history:["done"],message:"Stopped"}});
  await live(false);
  await click("library");
  await click("delete:0");
  await escapeTo(control("library"));
  await click("library");
  await click("delete:0");
  assert.equal((await sent()).action, "stop");
  await click("erase:0");
  assert.deepEqual(await sent(), {action:"scenario",op:"delete",name});
  await reply("delete", {name});
  await focused(control("library"));

  await nav("Телефон").click();
  assert.ok(await run.isHidden());
  await page.keyboard.press("F1");
  assert.equal((await sent()).op, "delete");
  const phoneNote = find(".phone-view .dev-note");
  assert.match(await phoneNote.innerText(),
    en ? /In development.*Discord.*Stop.*PC/ : /В разработке.*Discord.*Stop.*ПК/);
  assert.match(await find(".phone-guide").innerText(), /\/nl pair/);
  await find('[data-act="remote-control"]').click();
  assert.deepEqual(await sent(), {action:"remote-control"});
  const phone = {device:"Laptop <b>", paired:true, connected:true, mode:"nightcap",
    profile:"Fish <i>", start:true, minutes:90, statusOnly:true};
  await receive({phone});
  assert.equal(await find(".phone-allowed").count(), 1);
  assert.equal(await find(".phone-profile").count(), 0);
  await receive({phone:{...phone,statusOnly:false}});
  assert.ok(await phoneNote.isVisible());
  assert.equal(await find(".phone-allowed").count(), 2);
  assert.equal(await find(".phone-hero bdi").textContent(), phone.device);
  assert.equal(await find(".phone-profile bdi").textContent(), phone.profile);
  assert.match(await find(".phone-profile").innerText(), /90/);
  assert.match(await find(".phone-focus").innerText(), /Nightcap/);
  await noOverflow([375,420,705,908,1440,1197]);

  // A concurrent save may race with navigation. Never pop an overwrite
  // prompt over another page, silently overwrite the file or lose the edit.
  await nav("Сценарии").click();
  await reply("open", stored);
  await click("pick:0");
  await field("minutes").fill("41");
  await click("save");
  await click("store");
  const pending = await sent();
  assert.equal(pending.op, "save");
  assert.equal(pending.recipe.steps[0].minutes, 41);
  await nav("Профили").click();
  const conflict = {...stored,ok:false,conflict:true,error:"Name already exists"};
  await reply("save", conflict);
  assert.ok(await find("#studioModal").isHidden());
  await focused(nav("Профили"));
  assert.deepEqual(await sent(), pending);
  await nav("Сценарии").click();
  await reply("open", stored);
  assert.ok(await find("#studioModal").isHidden());
  assert.ok(await find(".st-note").isVisible());
  assert.match(await find(".st-meta").innerText(), en ? /Draft/ : /Черновик/);
  assert.equal(await field("minutes").inputValue(), "41");
  await click("save");
  await click("store");
  assert.deepEqual(await sent(), pending);
  await reply("save", conflict);
  assert.ok(await control("overwrite").isVisible());
  await escapeTo(control("save"));
  await click("new");
  await click("replace:new");
  await click("add");
  await click("remove");
  assert.equal(await find(".st-flow li").count(), 0);
  await focused(control("add"));
  assert.deepEqual(errors, []);
  assert.deepEqual(await page.evaluate(() => window.messages.filter(m => m.action === "start")), []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM || "/usr/bin/chromium"});
  try {
    for (const lang of ["ru","en"]) await check(browser, lang);
    console.log("PASS scenario editing, forward branches, local launch guards, library and phone permissions (RU/EN)");
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
